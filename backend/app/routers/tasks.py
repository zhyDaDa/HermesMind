from fastapi import APIRouter, Depends
from pydantic import BaseModel
from typing import List

from app.services.db_helper import get_db, DBHelper
from app.services.agent_service import AgentService, get_shared_agent_service
from app.services.ai_service import AIService


router = APIRouter(prefix="/tasks", tags=["tasks"])


def get_agent_service():
    return get_shared_agent_service()


def get_ai(
    db: DBHelper = Depends(get_db),
    agent_service: AgentService = Depends(get_agent_service),
):
    return AIService(db, agent_service)


class TaskCreateReq(BaseModel):
    prompt: str
    year: int
    month: int
    day: int
    hour: int
    minute: int
    platform: str = "web"


class TaskUpdateReq(TaskCreateReq):
    pass


class TaskDeleteReq(BaseModel):
    ids: List[str]


@router.get("")
def list_tasks(agent_service: AgentService = Depends(get_agent_service)):
    return {"tasks": agent_service.list_tasks()}


@router.post("")
def create_task(
    req: TaskCreateReq,
    ai: AIService = Depends(get_ai),
    agent_service: AgentService = Depends(get_agent_service),
):
    def cb(task_prompt: str, is_timed_task=True):
        ai.chat(task_prompt, is_timed_task=is_timed_task)

    task = agent_service.create_task(
        req.prompt,
        req.year,
        req.month,
        req.day,
        req.hour,
        req.minute,
        cb,
        platform=req.platform,
    )
    return task


@router.put("/{task_id}")
def update_task(
    task_id: str,
    req: TaskUpdateReq,
    ai: AIService = Depends(get_ai),
    agent_service: AgentService = Depends(get_agent_service),
):
    def cb(task_prompt: str, is_timed_task=True):
        ai.chat(task_prompt, is_timed_task=is_timed_task)

    task = agent_service.update_task(
        task_id,
        req.prompt,
        req.year,
        req.month,
        req.day,
        req.hour,
        req.minute,
        cb,
        platform=req.platform,
    )
    return task


@router.delete("")
def delete_tasks(
    req: TaskDeleteReq, agent_service: AgentService = Depends(get_agent_service)
):
    deleted = agent_service.delete_tasks(req.ids)
    return {"deleted": deleted}
