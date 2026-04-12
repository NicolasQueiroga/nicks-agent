"""Subagent task executor — runs a skill-driven mini ReAct loop.

The subagent has read-only tool access (``recall_memory_search``,
``read_skill``) and a configurable iteration limit.  It uses a
dedicated fast LLM provider (``subagent_openai_model``, default
``gpt-4.1-nano``) to minimize latency — no local-LLM fallback chain.
"""

import time
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models.agent_task import AgentTask
from app.services.redis.events import emit_event

logger = get_logger(__name__)

# Read-only tools available to subagents
_SUBAGENT_TOOL_TYPES: dict[str, str] = {
    "recall_memory_search": "retrieval",
    "read_skill": "skill",
}

_SUBAGENT_SYSTEM_PREFIX = (
    "Você é um subagente especializado executando uma tarefa em segundo plano.\n"
    "Você tem acesso somente-leitura à memória do usuário.\n\n"
    "## Ferramentas disponíveis\n"
    "- **recall_memory_search**(query) — buscar na memória de longo prazo\n"
    "- **read_skill**(name) — carregar instruções de uma skill\n\n"
    "Responda de forma concisa e direta. Não cumprimente. "
    "Foque em completar a tarefa solicitada.\n"
)


async def execute_agent_task(task_id: str, parent_run_id: str) -> None:
    """Execute a subagent task with a mini ReAct loop.

    This function runs in a background worker (Celery or asyncio).
    It loads the skill prompt, assembles context, and runs up to
    ``subagent_max_iterations`` tool-calling iterations.
    """
    from app.db.session import get_db_context
    from app.services.llm.providers import OpenAIProvider
    from app.services.memory.blocks import get_memory_blocks
    from app.services.memory.packer import format_blocks_for_prompt
    from app.services.tools.executor import execute_tool, format_tool_result_for_llm
    from app.services.tools.registry import get_active_tools
    from app.services.tools.skills import get_skill_prompt

    settings = get_settings()
    start_time = time.monotonic()

    # Dedicated fast provider — bypasses local-LLM fallback chain entirely
    provider = OpenAIProvider(model=settings.subagent_openai_model)

    async with get_db_context() as db:
        # Load task
        result = await db.execute(select(AgentTask).where(AgentTask.id == task_id))
        task = result.scalar_one_or_none()
        if task is None:
            logger.error("agent_task_not_found", task_id=task_id)
            return

        if task.status != "queued":
            logger.warning("agent_task_not_queued", task_id=task_id, status=task.status)
            return

        # Mark running
        task.status = "running"
        task.started_at = datetime.now(UTC)
        await db.commit()

        try:
            # Fetch skill prompt, memory blocks, and tools in parallel
            import asyncio as _aio

            skill_prompt, blocks, all_tools = await _aio.gather(
                get_skill_prompt(task.skill_name, db),
                get_memory_blocks(task.user_id, db),
                get_active_tools(db),
            )

            if skill_prompt is None:
                raise ValueError(f"Skill '{task.skill_name}' prompt not found.")

            blocks_prompt = format_blocks_for_prompt(blocks)

            # Build system prompt
            system_parts = [_SUBAGENT_SYSTEM_PREFIX]
            if skill_prompt:
                system_parts.append(f"## Instruções da skill '{task.skill_name}'\n{skill_prompt}")
            if blocks_prompt:
                system_parts.append(blocks_prompt)

            system_message = {"role": "system", "content": "\n\n".join(system_parts)}
            user_message = {"role": "user", "content": task.prompt}
            messages: list[dict[str, Any]] = [system_message, user_message]

            subagent_tools = [t for t in all_tools if t["function"]["name"] in _SUBAGENT_TOOL_TYPES]

            # Emit task.spawned on parent run stream
            await _emit_task_event(
                parent_run_id,
                "task.spawned",
                {
                    "task_id": task.id,
                    "skill_name": task.skill_name,
                    "prompt_preview": task.prompt[:100],
                },
            )

            # Mini ReAct loop
            final_content = ""
            iterations = 0

            for iteration in range(settings.subagent_max_iterations):
                iterations = iteration + 1
                llm_response = await provider.chat_complete(
                    messages, tools=subagent_tools if subagent_tools else None
                )

                tool_calls = llm_response.tool_calls or []
                if not tool_calls:
                    # No tool calls — text response is the result
                    final_content = llm_response.content or ""
                    break

                # Append assistant message with tool calls
                messages.append(
                    {
                        "role": "assistant",
                        "content": llm_response.content or "",
                        "tool_calls": [
                            {
                                "id": tc.id,
                                "type": "function",
                                "function": {"name": tc.name, "arguments": tc.arguments},
                            }
                            for tc in tool_calls
                        ],
                    }
                )

                # Execute read-only tools
                for tc in tool_calls:
                    if tc.name not in _SUBAGENT_TOOL_TYPES:
                        tool_result = {
                            "status": "error",
                            "message": f"Tool '{tc.name}' not available to subagents.",
                        }
                    else:
                        tool_result = await execute_tool(
                            tc.name, tc.arguments, task.user_id, db, _SUBAGENT_TOOL_TYPES
                        )
                    messages.append(format_tool_result_for_llm(tc.id, tool_result))
            else:
                # Iteration limit reached — use last content
                final_content = llm_response.content or "(Iteration limit reached)"

            # Store result
            duration_ms = int((time.monotonic() - start_time) * 1000)
            task.status = "completed"
            task.result = final_content
            task.finished_at = datetime.now(UTC)
            task.metadata_ = {
                "duration_ms": duration_ms,
                "iterations": iterations,
                "provider": provider.name,
                "model": provider.model,
            }
            await db.commit()
            await provider.close()

            # Emit task.completed on parent run stream
            await _emit_task_event(
                parent_run_id,
                "task.completed",
                {
                    "task_id": task.id,
                    "skill_name": task.skill_name,
                    "result_preview": final_content[:200],
                    "duration_ms": duration_ms,
                },
            )

            logger.info(
                "agent_task_completed",
                task_id=task.id,
                skill_name=task.skill_name,
                iterations=iterations,
                duration_ms=duration_ms,
            )

        except Exception as exc:
            logger.exception("agent_task_failed", task_id=task.id)
            duration_ms = int((time.monotonic() - start_time) * 1000)

            task.status = "failed"
            task.error = str(exc)
            task.finished_at = datetime.now(UTC)
            task.metadata_ = {"duration_ms": duration_ms}
            await db.commit()
            await provider.close()

            await _emit_task_event(
                parent_run_id,
                "task.failed",
                {
                    "task_id": task.id,
                    "skill_name": task.skill_name,
                    "error": task.error[:200] if task.error else "Unknown error",
                },
            )


async def _emit_task_event(run_id: str, event_type: str, data: dict[str, Any]) -> None:
    """Emit a task event on the parent run's SSE stream (best-effort)."""
    try:
        await emit_event(run_id, event_type, data)
    except Exception:
        logger.warning("task_event_emit_failed", run_id=run_id, event_type=event_type)
