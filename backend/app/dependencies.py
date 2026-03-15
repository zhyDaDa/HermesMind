from fastapi import Depends, HTTPException, status
from app.services.db_helper import get_db, DBHelper
from app.services.agent_service import get_shared_agent_service, AgentService
from app.services.ai_service import AIService


async def check_quota(
    db: DBHelper = Depends(get_db),
    agent_service: AgentService = Depends(get_shared_agent_service),
) -> AIService:
    """
    检查额度 → 通过则返回可用的 AIService 实例
    """
    # 优先复用共享 agent 上的 AIService，避免每次请求重复初始化
    ai = getattr(agent_service, "ai_service", None)
    if ai is None:
        ai = AIService(db, agent_service)
        agent_service.ai_service = ai

    try:
        # 检查主模型余额
        main_balance = await ai.check_balance()  # 你需要实现这个方法

        # 检查 embedding 余额（如果与主模型是同一个账号，可以复用）
        embedding_balance = await ai.check_embedding_balance()  # 待实现

        LOW_BALANCE_THRESHOLD = 1.0

        if main_balance is not None and main_balance <= LOW_BALANCE_THRESHOLD:
            raise HTTPException(
                status_code=429,
                detail="主对话模型余额不足（≤1元），暂时无法继续对话，请充值或稍后再试",
            )

        if embedding_balance is not None and embedding_balance <= LOW_BALANCE_THRESHOLD:
            raise HTTPException(
                status_code=429,
                detail="向量检索服务（Embedding）余额不足（≤1元），暂时无法使用长期记忆功能",
            )

        # 额度正常，返回 ai 实例
        return ai

    except HTTPException:
        raise
    except Exception as e:
        print(f"[Quota Check] 额度检查异常: {e}")
        raise HTTPException(
            status_code=503, detail="无法查询服务余额，请稍后再试或联系管理员"
        )
