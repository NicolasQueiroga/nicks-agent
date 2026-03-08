"""Run generation: LLM streaming, event emission, message persistence."""

import asyncio
import re
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import cast, func, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models import Message, Run, RunEvent
from app.db.session import get_db_context
from app.services.llm.selector import complete_with_fallback, stream_with_fallback
from app.services.memory.packer import pack_context
from app.services.memory.tools import (
    MEMORY_TOOLS,
    execute_memory_tool,
    format_tool_result_for_llm,
    get_memory_tool_names,
)
from app.services.redis.cache import compute_prompt_hash, get_cached_response, set_cached_response
from app.services.redis.events import emit_event, emit_events_batch
from app.services.redis.memory import sync_message_to_memory
from app.services.runs.lock import (
    clear_cancellation,
    is_cancellation_requested,
    release_run_lock,
)

logger = get_logger(__name__)


class CancellationError(Exception):
    """Raised when a run is cancelled by the user."""

    pass


def _strip_thinking_tags(content: str) -> tuple[str, list[str]]:
    """Strip ``<think>…</think>`` blocks from LLM output.

    Handles both properly closed and unclosed ``<think>`` tags (e.g. when the
    model is interrupted or produces a single thinking block without closing).

    Returns:
        (clean_content, traces) — the cleaned text and a list of extracted
        thinking-block contents.
    """
    traces: list[str] = []

    # Extract closed blocks first
    closed_matches = re.findall(r"<think>(.*?)</think>", content, flags=re.DOTALL)
    traces.extend(closed_matches)
    clean = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL)

    # Handle unclosed <think> — everything from <think> to end of string
    unclosed = re.search(r"<think>(.*)", clean, flags=re.DOTALL)
    if unclosed:
        traces.append(unclosed.group(1))
        clean = clean[: unclosed.start()]

    return clean.strip(), traces


def _extract_thinking_summary(trace: str) -> str:
    """Extract a short summary from a raw thinking trace for DB storage.

    Only the summary (first sentence, ≤120 chars) is persisted — not the full
    chain-of-thought.  The full trace is streamed ephemerally via SSE during the
    run but is intentionally discarded afterwards to keep DB rows small.

    Returns an empty string if the trace is blank.
    """
    trimmed = trace.strip()
    if not trimmed:
        return ""
    # First non-empty line
    first_line = next((ln for ln in trimmed.splitlines() if ln.strip()), trimmed)
    # First sentence
    match = re.search(r"^[^.!?]+[.!?]", first_line)
    summary = match.group(0).strip() if match else first_line.strip()
    return summary[:120]


def _extract_latest_sentence(buf: str) -> str:
    """Extract the latest complete sentence from a thinking buffer.

    Used to emit ``run.thinking_step`` events — human-readable sub-task
    descriptions instead of raw per-token CoT.  Returns the last sentence
    ending with ``.``, ``!`` or ``?``, trimmed to ≤120 chars.

    Returns an empty string if no complete sentence is found yet.
    """
    # Find all sentence boundaries in the buffer
    matches = list(re.finditer(r"[^.!?]*[.!?]", buf))
    if not matches:
        return ""
    last = matches[-1].group(0).strip()
    # Skip very short fragments like "Ok." or "Yes."
    if len(last) < 10 and len(matches) > 1:
        last = matches[-2].group(0).strip()
    return last[:120]


async def _stream_with_thinking_filter(
    token_stream: AsyncIterator[str],
) -> AsyncIterator[tuple[str, str]]:
    """
    Wraps a raw token stream and separates thinking traces from content.

    Qwen3 (and DeepSeek-R1) embed reasoning in <think>…</think> tags within
    the content stream. This generator routes tokens to the correct channel:

    Yields:
        ("content", token)        — real assistant content
        ("thinking", token)       — reasoning token (live, ephemeral)
        ("thinking_done", trace)  — complete thinking block (durable)

    Model compatibility:
    - Qwen3, DeepSeek-R1, any <think>-tag model: ✅ traces surfaced
    - OpenAI fallback (reasoning_content field): ✅ clean content, no traces
    - Stub: ✅ no tags, passes through as content
    """
    in_thinking = False
    thinking_buf = ""

    async for token in token_stream:
        if not in_thinking:
            if "<think>" in token:
                idx = token.find("<think>")
                # Emit content before the tag
                before = token[:idx]
                if before:
                    yield ("content", before)
                in_thinking = True
                thinking_buf = ""
                # Handle content after <think> on same token (edge case)
                after = token[idx + len("<think>") :]
                if after and "</think>" in after:
                    end_idx = after.find("</think>")
                    thinking_buf = after[:end_idx]
                    yield ("thinking", thinking_buf)
                    yield ("thinking_done", thinking_buf)
                    thinking_buf = ""
                    in_thinking = False
                    remainder = after[end_idx + len("</think>") :]
                    if remainder:
                        yield ("content", remainder)
                elif after:
                    thinking_buf += after
                    yield ("thinking", after)
            else:
                yield ("content", token)
        else:
            # Inside thinking block
            if "</think>" in token:
                idx = token.find("</think>")
                chunk = token[:idx]
                if chunk:
                    thinking_buf += chunk
                    yield ("thinking", chunk)
                yield ("thinking_done", thinking_buf)
                thinking_buf = ""
                in_thinking = False
                # Emit any content after </think>
                after = token[idx + len("</think>") :]
                if after:
                    yield ("content", after)
            else:
                thinking_buf += token
                yield ("thinking", token)

    # Flush: model stopped without closing </think> (rare but handle it)
    if in_thinking and thinking_buf:
        yield ("thinking_done", thinking_buf)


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
                    await asyncio.sleep(0.001)
            else:
                # =============================================================
                # Agentic loop: tool calling + final response
                # =============================================================
                # Phase 7 preview — the LLM can call memory tools before
                # producing its final text response.  The loop runs non-
                # streaming calls with tools; once the model returns text
                # (no tool calls), we either stream the final response OR
                # emit the buffered content word-by-word.
                # =============================================================

                settings = get_settings()
                memory_tool_names = get_memory_tool_names()
                tools = MEMORY_TOOLS if user_id else None
                used_tools = False  # track if any tool calls happened

                for iteration in range(settings.agent_max_iterations):
                    if await is_cancellation_requested(run_id):
                        raise CancellationError("Run cancelled by user")

                    # Non-streaming call with tools
                    llm_response, provider_name, model_name = await complete_with_fallback(
                        llm_messages, tools=tools
                    )

                    if not llm_response.has_tool_calls:
                        # LLM returned text — done with tool loop
                        break

                    # ---- Handle tool calls ----
                    used_tools = True

                    # Build the assistant message with tool_calls (OpenAI convention)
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
                        if tc.name in memory_tool_names and user_id:
                            tool_result = await execute_memory_tool(
                                tc.name, tc.arguments, user_id, db
                            )
                        else:
                            tool_result = {
                                "status": "error",
                                "message": f"Unknown tool: {tc.name}",
                            }

                        # Emit tool.finished SSE event
                        seq += 1
                        finished_event_data = {
                            "name": tc.name,
                            "tool_call_id": tc.id,
                            "result": tool_result,
                            "iteration": iteration,
                        }
                        await emit_event(run_id, "tool.finished", finished_event_data, seq)

                        # Track for DB persistence
                        tool_call_events.append(started_event_data)
                        tool_call_events.append(finished_event_data)

                        # Append tool result to messages for next iteration
                        llm_messages.append(format_tool_result_for_llm(tc.id, tool_result))

                    logger.info(
                        "agentic_loop_iteration",
                        run_id=run_id,
                        iteration=iteration,
                        tool_count=len(llm_response.tool_calls),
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

                # Now get the final response.  Two paths:
                # A) Tool calls happened → we already have llm_response.content from
                #    the last non-streaming call.  Emit it word-by-word (like cache).
                # B) No tool calls at all → stream the response for real-time UX.

                if used_tools:
                    # Path A: final response from the last chat_complete call.
                    # If the loop exited because no tool calls, llm_response.content
                    # has the text.  If it exited via iteration limit, it might have
                    # content too (or be empty).
                    final_content = llm_response.content or ""

                    # If the last response was still tool calls (iteration limit),
                    # make one more call without tools to get a text response.
                    if llm_response.has_tool_calls:
                        final_resp, provider_name, model_name = await complete_with_fallback(
                            llm_messages, tools=None
                        )
                        final_content = final_resp.content or ""

                    # --- llm.request + message.created ---
                    seq += 1
                    llm_request_data = {
                        "provider": provider_name,
                        "model": model_name,
                        "message_count": len(llm_messages),
                        "prompt_hash": prompt_hash,
                        "tool_iterations": iteration + 1,
                    }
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

                    # Emit content word-by-word (same pattern as cache hit)
                    # Strip any <think> blocks from the buffered content
                    clean_content, _tool_traces = _strip_thinking_tags(final_content)
                    thinking_traces.extend(_tool_traces)
                    words = clean_content.split(" ") if clean_content else []
                    for i, word in enumerate(words):
                        if i % 10 == 0 and await is_cancellation_requested(run_id):
                            raise CancellationError("Run cancelled by user")
                        token = f" {word}" if i > 0 else word
                        seq += 1
                        await emit_event(run_id, "assistant.token", {"token": token}, seq)
                        assistant_content += token
                        await asyncio.sleep(0.001)

                else:
                    # Path B: No tool calls — stream from LLM for real-time UX
                    # (re-call with streaming; the non-streaming call was one extra
                    # round trip, but only when tools are defined.  Optimization:
                    # if the first chat_complete returned content with no tool calls,
                    # we can use that directly instead of re-streaming.)
                    first_content = llm_response.content or ""

                    if first_content:
                        # Use the non-streaming response we already have
                        # --- llm.request + message.created ---
                        seq += 1
                        llm_request_data = {
                            "provider": provider_name,
                            "model": model_name,
                            "message_count": len(llm_messages),
                            "prompt_hash": prompt_hash,
                        }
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

                        # Strip thinking tags and emit word-by-word
                        clean_content, traces = _strip_thinking_tags(first_content)
                        for trace in traces:
                            thinking_traces.append(trace)
                            seq += 1
                            await emit_event(
                                run_id,
                                "run.thinking",
                                {
                                    "content": trace,
                                    "index": len(thinking_traces) - 1,
                                    "word_count": len(trace.split()),
                                },
                                seq,
                            )

                        words = clean_content.split(" ") if clean_content else []
                        for i, word in enumerate(words):
                            if i % 10 == 0 and await is_cancellation_requested(run_id):
                                raise CancellationError("Run cancelled by user")
                            token = f" {word}" if i > 0 else word
                            seq += 1
                            await emit_event(run_id, "assistant.token", {"token": token}, seq)
                            assistant_content += token
                            await asyncio.sleep(0.001)
                    else:
                        # Empty non-streaming response — fall back to streaming
                        token_stream, provider_name, model_name = await stream_with_fallback(
                            llm_messages
                        )

                        # --- llm.request + message.created in single pipeline ---
                        seq += 1
                        llm_request_data = {
                            "provider": provider_name,
                            "model": model_name,
                            "message_count": len(llm_messages),
                            "prompt_hash": prompt_hash,
                        }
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

                        # Stream tokens with cancellation check and thinking filter
                        try:
                            token_count = 0
                            thinking_step_buf = ""
                            last_emitted_step = ""
                            last_step_time: float | None = None
                            thinking_step_count = 0
                            _STEP_INTERVAL = 2.0
                            _MAX_STEPS = 5

                            async for kind, payload in _stream_with_thinking_filter(token_stream):
                                token_count += 1
                                if token_count % 10 == 0 and await is_cancellation_requested(
                                    run_id
                                ):
                                    raise CancellationError("Run cancelled by user")

                                if kind == "content":
                                    seq += 1
                                    await emit_event(
                                        run_id, "assistant.token", {"token": payload}, seq
                                    )
                                    assistant_content += payload

                                elif kind == "thinking":
                                    thinking_step_buf += payload
                                    now = time.monotonic()
                                    if thinking_step_count < _MAX_STEPS and (
                                        last_step_time is None
                                        or now - last_step_time >= _STEP_INTERVAL
                                    ):
                                        step = _extract_latest_sentence(thinking_step_buf)
                                        if step and step != last_emitted_step:
                                            await emit_event(
                                                run_id,
                                                "run.thinking_step",
                                                {"summary": step},
                                                seq,
                                            )
                                            last_emitted_step = step
                                            last_step_time = now
                                            thinking_step_count += 1

                                elif kind == "thinking_done":
                                    step = _extract_latest_sentence(thinking_step_buf)
                                    if step and step != last_emitted_step:
                                        await emit_event(
                                            run_id,
                                            "run.thinking_step",
                                            {"summary": step},
                                            seq,
                                        )
                                    thinking_step_buf = ""
                                    last_emitted_step = ""
                                    last_step_time = None
                                    thinking_step_count = 0
                                    thinking_traces.append(payload)
                                    seq += 1
                                    await emit_event(
                                        run_id,
                                        "run.thinking",
                                        {
                                            "content": payload,
                                            "index": len(thinking_traces) - 1,
                                            "word_count": len(payload.split()),
                                        },
                                        seq,
                                    )

                        except CancellationError:
                            raise
                        except Exception as e:
                            logger.error("token_stream_error", run_id=run_id, error=str(e))
                            raise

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

            # Update short-term memory
            await sync_message_to_memory(
                thread_id,
                assistant_message.id,
                "assistant",
                assistant_content,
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

            # Persist thinking traces — summary only, full content is ephemeral (SSE only).
            for i, trace in enumerate(thinking_traces):
                db_events.append(
                    RunEvent(
                        run_id=run_id,
                        seq=4 + i,
                        type="run.thinking",
                        data={
                            "summary": _extract_thinking_summary(trace),
                            "index": i,
                            "word_count": len(trace.split()),
                        },
                    )
                )

            # Persist tool call events (started + finished pairs)
            tool_seq_start = 4 + len(thinking_traces)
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
