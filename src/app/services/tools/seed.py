"""Seed system tools into the database on startup.

Defines the built-in tool catalog and upserts them idempotently.
New tools can be added here and will appear after a restart.
"""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.models.tool import Tool

logger = get_logger(__name__)


SYSTEM_TOOLS: list[dict[str, Any]] = [
    {
        "name": "core_memory_append",
        "display_name": "Adicionar à Memória",
        "description": (
            "Adicionar conteúdo a um bloco de memória. Os blocos estão sempre "
            "visíveis em toda conversa. Cada bloco tem um label "
            "(ex: 'human' para fatos do usuário, 'memoria' para lições). "
            "Use para salvar informações novas sobre o usuário."
        ),
        "parameters_schema": {
            "type": "object",
            "properties": {
                "label": {
                    "type": "string",
                    "description": (
                        "O label do bloco (ex: 'human', 'memoria'). "
                        "Veja seus blocos de memória atuais para labels disponíveis."
                    ),
                },
                "content": {
                    "type": "string",
                    "description": (
                        "O texto a adicionar. Pode ser um fato, observação ou nota. "
                        "Será adicionado em nova linha no final do bloco."
                    ),
                },
            },
            "required": ["label", "content"],
        },
        "tool_type": "memory",
    },
    {
        "name": "core_memory_replace",
        "display_name": "Substituir na Memória",
        "description": (
            "Encontrar e substituir texto em um bloco de memória. Use para "
            "atualizar informações desatualizadas (ex: mudar projeto atual "
            "do usuário ou corrigir um fato). O old_text deve ser exato."
        ),
        "parameters_schema": {
            "type": "object",
            "properties": {
                "label": {
                    "type": "string",
                    "description": "O label do bloco a editar (ex: 'human').",
                },
                "old_text": {
                    "type": "string",
                    "description": "O texto exato a encontrar e substituir.",
                },
                "new_text": {
                    "type": "string",
                    "description": "O texto de substituição.",
                },
            },
            "required": ["label", "old_text", "new_text"],
        },
        "tool_type": "memory",
    },
    {
        "name": "core_memory_remove",
        "display_name": "Remover da Memória",
        "description": (
            "Remover conteúdo específico de um bloco de memória. Use quando "
            "um fato não é mais relevante ou o usuário pede para esquecer "
            "algo. O conteúdo deve ser exato."
        ),
        "parameters_schema": {
            "type": "object",
            "properties": {
                "label": {
                    "type": "string",
                    "description": "O label do bloco (ex: 'human').",
                },
                "content": {
                    "type": "string",
                    "description": "O texto exato a remover do bloco.",
                },
            },
            "required": ["label", "content"],
        },
        "tool_type": "memory",
    },
    {
        "name": "recall_memory_search",
        "display_name": "Buscar Memória",
        "description": (
            "Buscar informações relevantes na memória de longo prazo. "
            "Use quando a memória passiva não trouxe o que precisa, "
            "ou quando quiser verificar se já viu algo antes. "
            "Retorna as memórias mais relevantes ordenadas por similaridade."
        ),
        "parameters_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Consulta em linguagem natural.",
                },
                "k": {
                    "type": "integer",
                    "description": "Número máximo de resultados (padrão 5).",
                },
            },
            "required": ["query"],
        },
        "tool_type": "retrieval",
    },
    {
        "name": "archival_memory_insert",
        "display_name": "Inserir Memória Arquival",
        "description": (
            "Armazenar um fato, observação ou nota importante na memória "
            "arquival de longo prazo. Diferente da memória principal (sempre "
            "visível), memórias arquivais são buscáveis via recall_memory_search. "
            "Use para informações que valem lembrar mas não cabem na memória principal."
        ),
        "parameters_schema": {
            "type": "object",
            "properties": {
                "content": {
                    "type": "string",
                    "description": "The text to store in archival memory.",
                },
                "metadata": {
                    "type": "object",
                    "description": ("Optional key-value metadata (e.g. source, topic)."),
                },
            },
            "required": ["content"],
        },
        "tool_type": "archival",
    },
    {
        "name": "read_skill",
        "display_name": "Ler Habilidade",
        "description": (
            "Carregar as instruções completas de uma habilidade. "
            "Use quando identificar uma habilidade relevante no catálogo "
            "<available_skills>. Retorna o prompt completo da habilidade."
        ),
        "parameters_schema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Nome da habilidade (ex: 'resumo').",
                },
            },
            "required": ["name"],
        },
        "tool_type": "skill",
    },
    {
        "name": "spawn_task",
        "display_name": "Criar Tarefa",
        "description": (
            "Criar uma tarefa em segundo plano executada por um subagente "
            "especializado. A tarefa usa uma skill como base de comportamento. "
            "Retorna imediatamente com um task_id. Use get_task_result para "
            "verificar o resultado depois."
        ),
        "parameters_schema": {
            "type": "object",
            "properties": {
                "skill_name": {
                    "type": "string",
                    "description": (
                        "Nome da skill que define o comportamento do subagente "
                        "(ex: 'resumo', 'organizador')."
                    ),
                },
                "prompt": {
                    "type": "string",
                    "description": (
                        "A instrução específica para o subagente. Inclua todo "
                        "o contexto necessário."
                    ),
                },
            },
            "required": ["skill_name", "prompt"],
        },
        "tool_type": "subagent",
    },
    {
        "name": "get_task_result",
        "display_name": "Ver Resultado da Tarefa",
        "description": (
            "Verificar o status e resultado de uma tarefa criada com spawn_task. "
            "Se a tarefa ainda está em execução, retorna o status atual. "
            "Se completou, retorna o resultado do subagente."
        ),
        "parameters_schema": {
            "type": "object",
            "properties": {
                "task_id": {
                    "type": "string",
                    "description": "O ID da tarefa retornado por spawn_task.",
                },
            },
            "required": ["task_id"],
        },
        "tool_type": "subagent",
    },
]


async def seed_system_tools(db: AsyncSession) -> int:
    """Upsert all system tools into the database.

    Idempotent — safe to call on every startup.  Existing tools are
    updated (description, schema, etc.) while preserving their ID and
    ``is_active`` state.

    Returns:
        Number of tools upserted.
    """
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    count = 0
    for tool_def in SYSTEM_TOOLS:
        stmt = pg_insert(Tool).values(
            name=tool_def["name"],
            display_name=tool_def["display_name"],
            description=tool_def["description"],
            parameters_schema=tool_def["parameters_schema"],
            tool_type=tool_def["tool_type"],
        )
        stmt = stmt.on_conflict_do_update(
            constraint="uq_tools_name",
            set_={
                "display_name": stmt.excluded.display_name,
                "description": stmt.excluded.description,
                "parameters_schema": stmt.excluded.parameters_schema,
                "tool_type": stmt.excluded.tool_type,
            },
        )
        await db.execute(stmt)
        count += 1

    await db.commit()
    logger.info("tools_seeded", count=count)
    return count
