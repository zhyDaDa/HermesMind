from fastapi import APIRouter, Depends
from typing import List
from pydantic import BaseModel
from app.services.db_helper import get_db, DBHelper

class DeleteRequest(BaseModel):
    ids: List[int]

router = APIRouter(prefix="/logs", tags=["logs"])

@router.get("")
def list_logs(page: int = 1, page_size: int = 20, db: DBHelper = Depends(get_db)):
    """分页获取消息日志"""
    if page < 1:
        page = 1
    offset = (page - 1) * page_size
    items = db.list_messages(limit=page_size, offset=offset)
    total = db.count_messages()
    return {
        "items": items,
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": (total + page_size - 1) // page_size,
    }

@router.delete("")
def delete_logs(req: DeleteRequest, db: DBHelper = Depends(get_db)):
    """批量删除消息日志"""
    count = db.delete_messages(req.ids)
    return {"ok": True, "deleted": count}

