"""Run generation: LLM streaming, event emission, message persistence."""

import asyncio
import json
import time
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import cast, func, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models import Message, Run, RunEvent
from app.db.session import get_db_context
from app.services.llm.selector import (
    complete_with_fallback,
    stream_final_with_fallback,
)
from app.services.memory.packer import pack_context
from app.services.redis.cache import compute_prompt_hash, get_cached_response, set_cached_response
from app.services.redis.events import emit_event, emit_events_batch
from app.services.redis.memory import sync_message_to_memory
from app.services.runs.lock import (
    clear_cancellation,
    is_cancellation_requested,
    release_run_lock,
)
from app.services.tools.executor import execute_tool, format_tool_result_for_llm
from app.services.tools.registry import get_active_tools, get_tool_type_map

logger = get_logger(__name__)


class CancellationError(Exception):
    """Raised when a run is cancelled by the user."""

    pass


def _make_iteration_label(
    tool_calls: list[tuple[str, str]],
) -> str:
    """Generate a short, action-oriented label for one agentic loop iteration.

    ``tool_calls`` is a list of ``(name, arguments_json)`` tuples.
    Returns e.g. ``"Updating human, persona"`` or ``"Thinking"``.
    """
    if not tool_calls:
        return "Thinking"

    append_labels: list[str] = []
    replace_labels: list[str] = []
    remove_labels: list[str] = []
    other_parts: list[str] = []

    for name, args_json in tool_calls:
        label = _parse_label_from_args(args_json)

        if name == "core_memory_append":
            if label and label not in append_labels:
                append_labels.append(label)
        elif name == "core_memory_replace":
            if label and label not in replace_labels:
                replace_labels.append(label)
        elif name == "core_memory_remove":
            if label and label not in remove_labels:
                remove_labels.append(label)
        elif name == "recall_memory_search":
            if "Searching memory" not in other_parts:
                other_parts.append("Searching memory")
        elif name == "archival_memory_insert":
            if "Archiving" not in other_parts:
                other_parts.append("Archiving")
        elif name == "read_skill":
            skill_name = _parse_name_from_args(args_json)
            part = f"Loading skill '{skill_name}'" if skill_name else "Loading skill"
            other_parts.append(part)
        elif name == "spawn_task":
            skill_name = _parse_name_from_args(args_json, key="skill_name")
            part = f"Spawning task '{skill_name}'" if skill_name else "Spawning task"
            other_parts.append(part)
        elif name == "get_task_result":
            if "Checking task result" not in other_parts:
                other_parts.append("Checking task result")
        else:
            part = f"Using {name}"
            if part not in other_parts:
                other_parts.append(part)

    parts: list[str] = []
    if append_labels:
        parts.append(f"Saving {', '.join(append_labels)}")
    if replace_labels:
        parts.append(f"Updating {', '.join(replace_labels)}")
    if remove_labels:
        parts.append(f"Removing {', '.join(remove_labels)}")
    parts.extend(other_parts)

    return "; ".join(parts) if parts else "Thinking"


def _parse_label_from_args(args_json: str) -> str:
    """Extract the ``label`` field from a tool call's JSON arguments."""
    try:
        args = json.loads(args_json)
        return args.get("label", "")
    except (json.JSONDecodeError, AttributeError):
        return ""


def _parse_name_from_args(args_json: str, *, key: str = "name") -> str:
    """Extract a named field from a tool call's JSON arguments."""
    try:
        args = json.loads(args_json)
        return args.get(key, "")
    except (json.JSONDecodeError, AttributeError):
        return ""


async def _update_run_status(
    db: AsyncSession,
    run_id: str,
    status: str,
    error: str | None = None,
    started: bool = False,
    finished: bool = False,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Update run status in database."""
    values: dict[str, Any] = {"status": status}

    if error is not None:
        values["error"] = error
    if started:
        values["started_at"] = datetime.now(UTC)
    if finished:
        values["finished_at"] = datetime.now(UTC)
    if metadata:
        # Server-side JSONB merge using PostgreSQL || operator
        values["metadata_"] = func.coalesce(Run.metadata_, cast({}, JSONB)).op("||")(
            cast(metadata, JSONB)
        )

    await db.execute(update(Run).where(Run.id == run_id).values(**values))
    await db.commit()


async def _stage_event_to_db(
    db: AsyncSession,
    run_id: str,
    seq: int,
    event_type: str,
    data: dict[str, Any] | None = None,
) -> None:
    """Stage an event for DB insert. Caller must commit."""
    event = RunEvent(
        run_id=run_id,
        seq=seq,
        type=event_type,
        data=data,
    )
    db.add(event)
    # Don't commit here, let caller manage transactions


async def run_generation(
    run_id: str,
    thread_id: str,
    use_cache: bool = True,
) -> None:
    """
    Execute the generation flow for a run.

    This is the main background task that:
    1. Updates run status to running
    2. Assembles the prompt from conversation history
    3. Checks cache for existing response
    4. Streams tokens from LLM provider
    5. Persists the assistant message
    6. Updates short-term memory
    7. Emits completion events (all meaningful events persisted to DB)

    Args:
        run_id: The run identifier
        thread_id: The thread identifier
        use_cache: Whether to check/use cache (default: True)
    """
    seq = 0
    generation_start: float | None = None

    try:
        async with get_db_context() as db:
            # Single query: run status + metadata + thread user_id (saves 1 DB round trip)
            from app.db.models import Thread

            result = await db.execute(
                select(Run.status, Run.metadata_, Thread.user_id)
                .join(Thread, Thread.id == Run.thread_id)
                .where(Run.id == run_id)
            )
            row = result.one_or_none()
            if row is None:
                logger.error("run_not_found", run_id=run_id)
                return
            current_status, run_metadata, user_id = row
            if current_status in ("completed", "failed", "cancelled"):
                logger.info("run_already_finished", run_id=run_id, status=current_status)
                return

            # Extract trigger info from run metadata (set by POST /v1/messages)
            trigger_message_id = (run_metadata or {}).get("trigger_message_id")

            # Check if cancellation was requested before we started
            if await is_cancellation_requested(run_id):
                logger.info("run_cancelled_before_start", run_id=run_id)
                await _update_run_status(
                    db, run_id, "cancelled", error="Cancelled before start", finished=True
                )
                cancel_data = {
                    "run_id": run_id,
                    "reason": "cancelled_before_start",
                    "partial_content_length": 0,
                }
                await emit_event(run_id, "run.cancelled", cancel_data, 1)
                await _stage_event_to_db(db, run_id, 1, "run.cancelled", cancel_data)
                await db.commit()
                await release_run_lock(thread_id, run_id)
                await clear_cancellation(run_id)
                return

            # Update status to running
            await _update_run_status(db, run_id, "running", started=True)
            generation_start = time.monotonic()

            # --- Emit run.created + run.started in single pipeline ---
            seq += 1
            created_data = {
                "run_id": run_id,
                "thread_id": thread_id,
                "user_id": user_id,
                "trigger_message_id": trigger_message_id,
            }
            started_data = {"run_id": run_id}
            seq += 1
            await emit_events_batch(
                run_id,
                [
                    ("run.created", created_data, seq - 1),
                    ("run.started", started_data, seq),
                ],
            )

            # Resolve trigger message content for semantic retrieval query.
            # A single lightweight SELECT by PK — avoids loading full history twice.
            trigger_content = ""
            if trigger_message_id:
                trigger_row = await db.execute(
                    select(Message.content).where(Message.id == trigger_message_id)
                )
                trigger_content = trigger_row.scalar_one_or_none() or ""

            # Build LLM context: system (tools + core memory + recalled) + history
            llm_messages = await pack_context(user_id, thread_id, trigger_content, db)
            logger.debug("context_packed", thread_id=thread_id, message_count=len(llm_messages))

            # Check cache
            prompt_hash = compute_prompt_hash(llm_messages)
            cached_response = None

            if use_cache:
                cached_response = await get_cached_response(prompt_hash)

            provider_name = "cache"
            model_name = "cache"
            assistant_content = ""
            thinking_traces: list[
                str
            ] = []  # one entry per <think>…</think> block; empty for non-reasoning models
            tool_call_events: list[dict[str, Any]] = []  # persisted to DB

            if cached_response:
                # --- Cache hit + message.created in single pipeline ---
                logger.info("cache_hit", run_id=run_id, prompt_hash=prompt_hash)
                seq += 1
                cache_hit_data = {"prompt_hash": prompt_hash, "provider": "cache"}
                seq += 1
                msg_created_data = {"role": "assistant", "provider": "cache", "model": "cache"}
                await emit_events_batch(
                    run_id,
                    [
                        ("llm.cache_hit", cache_hit_data, seq - 1),
                        ("message.created", msg_created_data, seq),
                    ],
                )

                # Stream cached response as tokens (for consistent client behavior).
                # Minimal 1ms yield (was 10ms — 100-word response took 1s of fake delay).
                words = cached_response.split(" ")
                for i, word in enumerate(words):
                    if i % 10 == 0 and await is_cancellation_requested(run_id):
                        logger.info("run_cancelled_during_cache_stream", run_id=run_id)
                        raise CancellationError("Run cancelled by user")

                    token = f" {word}" if i > 0 else word
                    seq += 1
                    await emit_event(run_id, "assistant.token", {"token": token}, seq)
                    assistant_content += token
                    await asyncio.sleep(0)  # yield to event loop
            else:
                # =============================================================
                # Agentic loop: tool calling + final response
                # =============================================================
                # The LLM can call memory tools before producing its final text
                # response.  The loop runs non-streaming calls with tools; once
                # the model returns text (no tool calls), we emit the response.
                #
                # Final response delivery:
                # - After tool calls → real streaming via stream_final_with_fallback
                # - No tool calls → word-by-word from buffered content (no extra call)
                # =============================================================

                settings = get_settings()
                tool_defs = await get_active_tools(db) if user_id else None
                tool_type_map = await get_tool_type_map(db) if user_id else {}
                tools = tool_defs
                used_tools = False  # track if any tool calls happened
                iteration = 0  # visible outside the loop for metadata

                # Each iteration is: think → (optional tool calls).
                # We track per-iteration duration so the frontend can show
                # "💭 Checking preferences · 12.4s" next to each step.
                iteration_durations: list[int] = []  # ms per iteration
                archival_item_ids: list[str] = []  # IDs for post-commit embedding

                for iteration in range(settings.agent_max_iterations):
                    if await is_cancellation_requested(run_id):
                        raise CancellationError("Run cancelled by user")

                    iter_start = time.monotonic()

                    # Tell the client we're about to think (show spinner)
                    seq += 1
                    await emit_event(
                        run_id,
                        "run.thinking_started",
                        {"iteration": iteration},
                        seq,
                    )

                    # Non-streaming call with tools.
                    # The provider strips <think> blocks automatically —
                    # llm_response.content is clean, traces are in .thinking.
                    llm_response, provider_name, model_name = await complete_with_fallback(
                        llm_messages, tools=tools
                    )

                    if not llm_response.has_tool_calls:
                        # LLM returned text — done with tool loop.
                        iter_duration_ms = int((time.monotonic() - iter_start) * 1000)
                        iteration_durations.append(iter_duration_ms)
                        thinking_traces.extend(llm_response.thinking)

                        # Emit a thinking event if the model actually reasoned
                        # (has thinking traces), so the frontend can show a chip.
                        if llm_response.thinking:
                            seq += 1
                            await emit_event(
                                run_id,
                                "run.thinking",
                                {
                                    "summary": "Thinking",
                                    "duration_ms": iter_duration_ms,
                                    "iteration": iteration,
                                },
                                seq,
                            )
                        break

                    # ---- Handle tool calls ----
                    used_tools = True

                    # Build the assistant message with tool_calls (OpenAI convention).
                    # Content is already clean (provider stripped thinking).
                    tool_calls_for_msg = [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {"name": tc.name, "arguments": tc.arguments},
                        }
                        for tc in llm_response.tool_calls
                    ]
                    assistant_tool_msg: dict[str, Any] = {
                        "role": "assistant",
                        "content": llm_response.content or "",
                        "tool_calls": tool_calls_for_msg,
                    }
                    llm_messages.append(assistant_tool_msg)

                    for tc in llm_response.tool_calls:
                        tool_start = time.monotonic()

                        # Emit tool.started SSE event
                        seq += 1
                        started_event_data = {
                            "name": tc.name,
                            "arguments": tc.arguments,
                            "tool_call_id": tc.id,
                            "iteration": iteration,
                        }
                        await emit_event(run_id, "tool.started", started_event_data, seq)

                        tool_result: dict[str, Any]
                        if tc.name in tool_type_map and user_id:
                            tool_result = await execute_tool(
                                tc.name,
                                tc.arguments,
                                user_id,
                                db,
                                tool_type_map,
                                parent_run_id=run_id,
                            )
                        else:
                            tool_result = {
                                "status": "error",
                                "message": f"Unknown tool: {tc.name}",
                            }

                        # Collect archival item IDs for post-commit embedding
                        archival_id = tool_result.pop("_archival_item_id", None)
                        if archival_id:
                            archival_item_ids.append(archival_id)

                        tool_duration_ms = int((time.monotonic() - tool_start) * 1000)

                        # Emit tool.finished SSE event (with per-tool duration)
                        seq += 1
                        finished_event_data = {
                            "name": tc.name,
                            "tool_call_id": tc.id,
                            "result": tool_result,
                            "iteration": iteration,
                            "duration_ms": tool_duration_ms,
                        }
                        await emit_event(run_id, "tool.finished", finished_event_data, seq)

                        # Track for DB persistence
                        tool_call_events.append(started_event_data)
                        tool_call_events.append(finished_event_data)

                        # Append tool result to messages for next iteration
                        llm_messages.append(format_tool_result_for_llm(tc.id, tool_result))

                    # Measure full iteration duration (thinking + tool execution)
                    iter_duration_ms = int((time.monotonic() - iter_start) * 1000)
                    iteration_durations.append(iter_duration_ms)

                    # ONE run.thinking event per iteration — label based on tools called
                    thinking_traces.extend(llm_response.thinking)
                    tc_pairs = [(tc.name, tc.arguments) for tc in llm_response.tool_calls]
                    label = _make_iteration_label(tc_pairs)
                    seq += 1
                    await emit_event(
                        run_id,
                        "run.thinking",
                        {
                            "summary": label,
                            "duration_ms": iter_duration_ms,
                            "iteration": iteration,
                        },
                        seq,
                    )

                    logger.info(
                        "agentic_loop_iteration",
                        run_id=run_id,
                        iteration=iteration,
                        tool_count=len(llm_response.tool_calls),
                        duration_ms=iter_duration_ms,
                    )
                else:
                    # Hit iteration limit
                    logger.warning(
                        "agentic_loop_limit_reached",
                        run_id=run_id,
                        max_iterations=settings.agent_max_iterations,
                    )
                    seq += 1
                    await emit_event(
                        run_id,
                        "run.iteration_limit",
                        {"max_iterations": settings.agent_max_iterations},
                        seq,
                    )

                # --- llm.request + message.created ---
                seq += 1
                llm_request_data: dict[str, Any] = {
                    "provider": provider_name,
                    "model": model_name,
                    "message_count": len(llm_messages),
                    "prompt_hash": prompt_hash,
                }
                if used_tools:
                    llm_request_data["tool_iterations"] = iteration + 1
                seq += 1
                msg_created_data = {
                    "role": "assistant",
                    "provider": provider_name,
                    "model": model_name,
                }
                await emit_events_batch(
                    run_id,
                    [
                        ("llm.request", llm_request_data, seq - 1),
                        ("message.created", msg_created_data, seq),
                    ],
                )

                # --- Emit run.responding — tells the frontend to close the
                # thinking spinner and show "Composing response..." ---
                seq += 1
                await emit_event(
                    run_id,
                    "run.responding",
                    {"provider": provider_name},
                    seq,
                )

                # --- Final response delivery ---
                # Case A: Tool calls happened OR iteration limit with tool calls
                #   → real streaming via stream_final_with_fallback (best UX
                #     after the user has already waited through tool steps)
                # Case B: No tool calls — content already in llm_response
                #   → word-by-word from buffer (no extra LLM call)
                if used_tools or llm_response.has_tool_calls:
                    # Stream the final composing response live
                    try:
                        token_stream, provider_name, model_name = await stream_final_with_fallback(
                            llm_messages
                        )
                        token_count = 0
                        async for token in token_stream:
                            token_count += 1
                            if token_count % 10 == 0 and await is_cancellation_requested(run_id):
                                raise CancellationError("Run cancelled by user")
                            seq += 1
                            await emit_event(run_id, "assistant.token", {"token": token}, seq)
                            assistant_content += token
                    except CancellationError:
                        raise
                    except Exception as stream_err:
                        logger.error("final_stream_error", run_id=run_id, error=str(stream_err))
                        raise
                else:
                    # Emit buffered content word-by-word (no extra LLM call)
                    final_content = llm_response.content or ""
                    words = final_content.split(" ") if final_content else []
                    for i, word in enumerate(words):
                        if i % 10 == 0 and await is_cancellation_requested(run_id):
                            raise CancellationError("Run cancelled by user")
                        token = f" {word}" if i > 0 else word
                        seq += 1
                        await emit_event(run_id, "assistant.token", {"token": token}, seq)
                        assistant_content += token
                        await asyncio.sleep(0)  # yield to event loop

                # Cache the response (skip if tools were used — context changed)
                if assistant_content and provider_name != "stub" and not used_tools:
                    await set_cached_response(prompt_hash, assistant_content)

            # --- assistant.completed (persisted) ---
            seq += 1
            await emit_event(
                run_id,
                "assistant.completed",
                {
                    "content_length": len(assistant_content),
                    "provider": provider_name,
                    "model": model_name,
                },
                seq,
            )

            # Persist assistant message
            assistant_message = Message(
                thread_id=thread_id,
                role="assistant",
                content=assistant_content,
                metadata_={"run_id": run_id, "provider": provider_name, "model": model_name},
            )
            db.add(assistant_message)
            await db.flush()

            # Update short-term memory (fire-and-forget — non-critical path)
            asyncio.create_task(
                sync_message_to_memory(
                    thread_id,
                    assistant_message.id,
                    "assistant",
                    assistant_content,
                )
            )

            # Calculate duration
            duration_ms = (
                int((time.monotonic() - generation_start) * 1000) if generation_start else None
            )

            # --- Persist all meaningful events to DB (batched add_all) ---
            db_events: list[RunEvent] = [
                RunEvent(run_id=run_id, seq=1, type="run.created", data=created_data),
                RunEvent(run_id=run_id, seq=2, type="run.started", data=started_data),
                RunEvent(
                    run_id=run_id,
                    seq=3,
                    type="llm.cache_hit" if cached_response else "llm.request",
                    data=cache_hit_data if cached_response else llm_request_data,
                ),
            ]

            # Persist one run.thinking event per iteration that had thinking or tools.
            # Build labels from persisted tool_call_events so they match the SSE events.
            iter_tool_pairs: dict[int, list[tuple[str, str]]] = {}
            for evt in tool_call_events:
                if "arguments" in evt:  # tool.started events have arguments
                    it = evt.get("iteration", 0)
                    iter_tool_pairs.setdefault(it, []).append(
                        (evt.get("name", "unknown"), evt.get("arguments", "{}"))
                    )

            thinking_event_count = 0
            for i, dur_ms in enumerate(iteration_durations):
                pairs = iter_tool_pairs.get(i, [])
                has_thinking = bool(thinking_traces)
                # Persist for tool-calling iterations, or the final iteration if
                # the model had thinking traces (reasoning model w/o tool calls).
                if not pairs and not (i == len(iteration_durations) - 1 and has_thinking):
                    continue
                label = _make_iteration_label(pairs) if pairs else "Thinking"
                db_events.append(
                    RunEvent(
                        run_id=run_id,
                        seq=4 + thinking_event_count,
                        type="run.thinking",
                        data={
                            "summary": label,
                            "duration_ms": dur_ms,
                            "iteration": i,
                        },
                    )
                )
                thinking_event_count += 1

            # Persist tool call events (started + finished pairs)
            tool_seq_start = 4 + thinking_event_count
            for i, evt in enumerate(tool_call_events):
                event_type = "tool.started" if "arguments" in evt else "tool.finished"
                db_events.append(
                    RunEvent(
                        run_id=run_id,
                        seq=tool_seq_start + i,
                        type=event_type,
                        data=evt,
                    )
                )

            db_events.extend(
                [
                    RunEvent(run_id=run_id, seq=seq, type="message.created", data=msg_created_data),
                    RunEvent(
                        run_id=run_id,
                        seq=seq,
                        type="assistant.completed",
                        data={
                            "message_id": assistant_message.id,
                            "content_length": len(assistant_content),
                            "provider": provider_name,
                            "model": model_name,
                        },
                    ),
                ]
            )
            db.add_all(db_events)

            completed_data = {
                "run_id": run_id,
                "message_id": assistant_message.id,
                "provider": provider_name,
                "model": model_name,
                "duration_ms": duration_ms,
                "input_message_count": len(llm_messages),
                "output_word_count": len(assistant_content.split()),
            }
            await _stage_event_to_db(db, run_id, seq + 1, "run.completed", completed_data)

            # Update run to completed
            await _update_run_status(
                db,
                run_id,
                "completed",
                finished=True,
                metadata={
                    "provider": provider_name,
                    "model": model_name,
                    "message_id": assistant_message.id,
                    "duration_ms": duration_ms,
                    "output_word_count": len(assistant_content.split()),
                },
            )

            # --- Emit run.completed to SSE ---
            seq += 1
            await emit_event(run_id, "run.completed", completed_data, seq)

            logger.info(
                "run_completed",
                run_id=run_id,
                provider=provider_name,
                model=model_name,
                content_length=len(assistant_content),
                duration_ms=duration_ms,
            )

            # Release the run lock
            await release_run_lock(thread_id, run_id)

            # --- Trigger embedding pipeline (fire-and-forget) ---
            embed_ids = [mid for mid in [trigger_message_id, assistant_message.id] if mid]
            if embed_ids:
                try:
                    from app.worker.tasks import enqueue_embed_messages

                    enqueue_embed_messages(embed_ids, user_id=user_id)
                except Exception as embed_err:
                    # Never fail the run because of embedding issues
                    logger.warning(
                        "embed_trigger_failed",
                        run_id=run_id,
                        error=str(embed_err),
                    )

            # --- Embed archival memory items created during tool calls ---
            if archival_item_ids:
                try:
                    from app.worker.tasks import enqueue_embed_archival_items

                    enqueue_embed_archival_items(archival_item_ids, user_id or "")
                except Exception as embed_err:
                    logger.warning(
                        "archival_embed_trigger_failed",
                        run_id=run_id,
                        item_ids=archival_item_ids,
                        error=str(embed_err),
                    )

    except CancellationError:
        # Handle cancellation
        logger.info("run_cancelled", run_id=run_id, partial_content_length=len(assistant_content))

        try:
            async with get_db_context() as db:
                partial_message_id: str | None = None

                # Save partial message if there's any content
                if assistant_content:
                    run_result = await db.execute(select(Run.started_at).where(Run.id == run_id))
                    run_started_at = run_result.scalar_one_or_none()

                    partial_message = Message(
                        thread_id=thread_id,
                        role="assistant",
                        content=assistant_content,
                        status="partial",
                        metadata_={"run_id": run_id, "cancelled": True},
                    )
                    if run_started_at:
                        partial_message.created_at = run_started_at
                    db.add(partial_message)
                    await db.flush()
                    partial_message_id = partial_message.id

                    logger.info(
                        "partial_message_saved",
                        run_id=run_id,
                        message_id=partial_message.id,
                        content_length=len(assistant_content),
                    )

                    await _update_run_status(
                        db,
                        run_id,
                        "cancelled",
                        error="Cancelled by user",
                        finished=True,
                        metadata={"message_id": partial_message.id},
                    )
                else:
                    await _update_run_status(
                        db, run_id, "cancelled", error="Cancelled by user", finished=True
                    )

                # Consistent cancelled data for both Redis and DB
                cancelled_data = {
                    "run_id": run_id,
                    "reason": "cancelled_by_user",
                    "partial_message_id": partial_message_id,
                    "partial_content_length": len(assistant_content),
                }
                await _stage_event_to_db(db, run_id, seq + 1, "run.cancelled", cancelled_data)
                await db.commit()
        except Exception as db_error:
            logger.error("run_status_update_failed", run_id=run_id, error=str(db_error))

        # Emit cancellation event (same data as DB)
        seq += 1
        await emit_event(run_id, "run.cancelled", cancelled_data, seq)

        # Clean up
        await release_run_lock(thread_id, run_id)
        await clear_cancellation(run_id)

    except Exception as e:
        logger.error("run_failed", run_id=run_id, error=str(e))

        error_type = type(e).__name__

        # Update run to failed
        try:
            async with get_db_context() as db:
                await _update_run_status(db, run_id, "failed", error=str(e), finished=True)

                failed_data = {
                    "run_id": run_id,
                    "error": str(e),
                    "error_type": error_type,
                }
                await _stage_event_to_db(db, run_id, seq + 1, "run.failed", failed_data)
                await db.commit()
        except Exception as db_error:
            logger.error("run_status_update_failed", run_id=run_id, error=str(db_error))

        # Single run.failed event (removed redundant "error" event)
        seq += 1
        await emit_event(
            run_id,
            "run.failed",
            {"run_id": run_id, "error": str(e), "error_type": error_type},
            seq,
        )

        # Release the run lock
        await release_run_lock(thread_id, run_id)


def start_generation_task(run_id: str, thread_id: str) -> asyncio.Task[None] | str:
    """
    Start a background generation task.

    Uses Celery if USE_CELERY=true, otherwise uses asyncio.

    Args:
        run_id: The run identifier
        thread_id: The thread identifier

    Returns:
        The asyncio Task (if using asyncio) or Celery task ID (if using Celery)
    """
    settings = get_settings()

    if settings.use_celery:
        # Use Celery for production
        from app.worker.tasks import enqueue_generation

        task_id = enqueue_generation(run_id, thread_id)
        logger.info(
            "generation_started_celery",
            run_id=run_id,
            thread_id=thread_id,
            celery_task_id=task_id,
        )
        return task_id
    else:
        # Use asyncio for development
        task = asyncio.create_task(run_generation(run_id, thread_id))
        task.add_done_callback(lambda t: _task_done_callback(t, run_id))
        logger.info(
            "generation_started_asyncio",
            run_id=run_id,
            thread_id=thread_id,
        )
        return task


def _task_done_callback(task: asyncio.Task[None], run_id: str) -> None:
    """Handle task completion/failure."""
    if task.cancelled():
        logger.warning("generation_task_cancelled", run_id=run_id)
    elif task.exception():
        logger.error(
            "generation_task_exception",
            run_id=run_id,
            error=str(task.exception()),
        )
