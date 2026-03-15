from fastapi import APIRouter, Depends
from typing import List, Optional
from pydantic import BaseModel
from app.services.db_helper import get_db, DBHelper


class DeleteRequest(BaseModel):
    ids: List[int]


class RefineRequest(BaseModel):
    # 是否执行各步骤
    do_expire: bool = True
    do_merge: bool = True
    do_promote: bool = True

    # promote 仅对最近 N 小时 expired 的记录做反刍
    promote_hours: int = 72

    # 是否在精炼后跑 meditate（会写入 memory_changes）
    do_meditate: bool = False
    fromTime: Optional[str] = None
    toTime: Optional[str] = None

    # debug print 开关
    debug: bool = True


router = APIRouter(prefix="/memory", tags=["memory"])


@router.get("")
def list_memory(page: int = 1, page_size: int = 20, db: DBHelper = Depends(get_db)):
    """分页获取记忆记录"""
    if page < 1:
        page = 1
    offset = (page - 1) * page_size
    items = db.list_memory_changes(limit=page_size, offset=offset)
    total = db.count_memory_changes()
    return {
        "items": items,
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": (total + page_size - 1) // page_size,
    }


@router.post("")
def add_memory(key: str, value: str, reason: str = "", db: DBHelper = Depends(get_db)):
    """添加新的记忆记录"""
    db.add_memory_change(key, None, value, reason)
    return {"ok": True}


@router.delete("")
def delete_memory(req: DeleteRequest, db: DBHelper = Depends(get_db)):
    """批量删除记忆记录"""
    count = db.delete_memory_changes(req.ids)
    return {"ok": True, "deleted": count}


@router.post("/meditate")
def mediate_memory(fromTime: str, toTime: str, db: DBHelper = Depends(get_db)):
    """触发每日自我反思，生成新的长期记忆"""
    from app.services.ai_service import AIService

    ai_service = AIService(db)
    reflection = ai_service.meditate(fromTime, toTime)
    if reflection:
        return {"ok": True, "reflection": reflection}
    else:
        return {"ok": False, "error": "Meditation failed"}


@router.post("/refine")
def refine_memory(req: RefineRequest, db: DBHelper = Depends(get_db)):
    """
    触发记忆精炼：
    - 去重合并
    - 过期标记
    - 过期反刍提升
    - 可选：精炼后调用 ai_service.meditate() 写入 memory_changes
    """
    # 懒导入，避免 router import 链过长
    from app.services.memory_store import MemoryStore
    from app.services.memory_refiner import MemoryRefiner

    # 你项目里 llm_callable 的获取方式可能不同：
    # 如果你已经有统一的 llm_callable（比如在 AIService 里），你可以在这里替换注入。
    # 这里先给一个“无 llm_callable 也能跑”的版本（promote 会自动跳过）。
    llm_callable = None

    store = MemoryStore(db)
    refiner = MemoryRefiner(store, llm_callable=llm_callable, debug=req.debug)

    stats = refiner.run(
        do_expire=req.do_expire,
        do_merge=req.do_merge,
        do_promote=req.do_promote,
        promote_hours=req.promote_hours,
        do_meditate=req.do_meditate,
        fromTime=req.fromTime,
        toTime=req.toTime,
    )

    return stats
