import os
import re
import json
import hashlib
from typing import List, Optional, Dict, Any
from datetime import datetime, timedelta

from openai import OpenAI

from app.services.db_helper import DBHelper
from app.models.memory import ConversationTurn, SystemPrompt
from app.services.util_service import get_tz_offset_str
from app.services.neo4j_helper import Neo4jHelper


def _iso_now() -> str:
    return datetime.now().isoformat()


class MemoryStore:
    """
    负责写入 SQL 审计 + Neo4j 语义记忆图谱。
    本版本固定 schema_version=1，写入会补齐通用字段，Schedule 会强制具备 expire_at（用于过期治理与检索过滤）。
    """

    SCHEMA_VERSION = 1

    def __init__(self, db: DBHelper):
        self.db = db

        # ---- thresholds (可用 env 调整) ----
        self.merge_threshold = float(os.getenv("MEMORY_MERGE_THRESHOLD", "0.92"))
        self.relate_threshold = float(os.getenv("MEMORY_RELATE_THRESHOLD", "0.80"))
        self.relate_top_k = int(os.getenv("MEMORY_RELATE_TOPK", "2"))

        # schedule TTL 默认（小时）
        self.schedule_default_ttl_hours = int(
            os.getenv("MEMORY_SCHEDULE_TTL_HOURS", "72")
        )
        # episodic 默认也给一个“弱过期”，防止太旧的事件永远污染检索（你不想要可设为 0）
        self.episodic_default_ttl_hours = int(
            os.getenv("MEMORY_EPISODIC_TTL_HOURS", "0")
        )
        self.enable_episodic_recall = (
            str(os.getenv("MEMORY_ENABLE_EPISODIC_RECALL", "0")).strip() == "1"
        )

        # 1) Neo4j
        try:
            self.neo4j = Neo4jHelper()
            self._init_vector_indexes()
        except Exception as e:
            print(f"[MemoryStore] Neo4j init failed: {e}")
            self.neo4j = None

        # 2) Embedding client（只做 embeddings）
        self.embedding_model = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")

        api_key = os.getenv("EMBEDDING_API_KEY") or os.getenv("OPENAI_API_KEY")
        base_url = os.getenv("EMBEDDING_API_BASE") or os.getenv("OPENAI_API_BASE")

        try:
            self.embedding_client = OpenAI(api_key=api_key, base_url=base_url)
            print(
                f"[MemoryStore] Embedding Client initialized. Model: {self.embedding_model}, Base: {base_url}"
            )
        except Exception as e:
            print(f"[MemoryStore] Embedding client init failed: {e}")
            self.embedding_client = None

        # 3) Merge LLM（chat）
        self.merge_model = (
            os.getenv("MEMORY_MERGE_MODEL") or os.getenv("AI_MODEL") or ""
        )
        merge_key = (
            os.getenv("MEMORY_MERGE_API_KEY") or os.getenv("OPENAI_API_KEY") or ""
        )
        merge_base = (
            os.getenv("MEMORY_MERGE_API_BASE") or os.getenv("OPENAI_API_BASE") or ""
        )

        self.merge_client: Optional[OpenAI] = None
        if self.merge_model and merge_key and merge_base:
            try:
                self.merge_client = OpenAI(api_key=merge_key, base_url=merge_base)
                print(
                    f"[MemoryStore] Merge LLM enabled. Model: {self.merge_model}, Base: {merge_base}"
                )
            except Exception as e:
                print(f"[MemoryStore] Merge LLM init failed: {e}")
                self.merge_client = None

    def _init_vector_indexes(self):
        if not self.neo4j:
            return
        dim = int(os.getenv("EMBEDDING_DIMENSION", "1536"))
        self.neo4j.create_vector_index_if_not_exists(
            "instruction_vec", "Instruction", "embedding", dim
        )
        self.neo4j.create_vector_index_if_not_exists(
            "skill_vec", "Skill", "embedding", dim
        )
        self.neo4j.create_vector_index_if_not_exists(
            "episodic_vec", "Episodic", "embedding", dim
        )
        self.neo4j.create_vector_index_if_not_exists(
            "profile_vec", "Profile", "embedding", dim
        )
        self.neo4j.create_vector_index_if_not_exists(
            "schedule_vec", "Schedule", "embedding", dim
        )

    # ========= small utils =========

    @staticmethod
    def _normalize_text(text: str) -> str:
        if not text:
            return ""
        t = text.strip().lower()
        t = re.sub(r"\s+", "", t)
        t = re.sub(r"[，。！？；：、,.!?:;\"'“”‘’（）()\[\]{}<>《》\-—_]", "", t)
        return t

    def _make_memory_id(self, type_: str, text: str) -> str:
        base = f"{type_.strip().lower()}|{self._normalize_text(text)}"
        return hashlib.sha1(base.encode("utf-8")).hexdigest()[:12]

    def _get_embedding(self, text: str) -> List[float]:
        if not self.embedding_client:
            return []
        try:
            resp = self.embedding_client.embeddings.create(
                input=[text.replace("\n", " ")], model=self.embedding_model
            )
            return resp.data[0].embedding
        except Exception as e:
            print(f"[MemoryStore] Embedding failed: {e}")
            return []

    def _index_name_for_type(self, type_: str) -> Optional[str]:
        t = (type_ or "").strip().lower()
        if t == "instruction":
            return "instruction_vec"
        if t == "skill":
            return "skill_vec"
        if t == "episodic":
            return "episodic_vec"
        if t == "profile":
            return "profile_vec"
        if t == "schedule":
            return "schedule_vec"
        return None

    def _merge_texts(self, old_text: str, new_text: str) -> str:
        old_text = (old_text or "").strip()
        new_text = (new_text or "").strip()
        if not old_text:
            return new_text
        if not new_text:
            return old_text
        if old_text == new_text:
            return old_text

        if self.merge_client and self.merge_model:
            try:
                prompt = (
                    "你是记忆精炼器。把两条表达相同/高度相似的中文记忆合并成【一句】更干净、更客观的陈述。\n"
                    "要求：\n"
                    "- 只输出一句话，不要编号，不要解释\n"
                    "- 尽量保留信息量更大的表述，但不要重复\n\n"
                    f"记忆A：{old_text}\n"
                    f"记忆B：{new_text}\n"
                    "合并后一句话："
                )
                resp = self.merge_client.chat.completions.create(
                    model=self.merge_model,
                    messages=[
                        {"role": "system", "content": "只输出合并后的一句话。"},
                        {"role": "user", "content": prompt},
                    ],
                    temperature=0.2,
                    max_tokens=120,
                )
                merged = (resp.choices[0].message.content or "").strip()
                if merged:
                    return merged
            except Exception as e:
                print(f"[MemoryStore] Merge LLM failed, fallback to heuristic. err={e}")

        # heuristic fallback
        winner, loser = (
            (new_text, old_text)
            if len(new_text) > len(old_text)
            else (old_text, new_text)
        )
        if loser and loser in winner:
            return winner
        merged = f"{winner}；补充：{loser}"
        return winner if len(merged) > 120 else merged

    # ========= validity/expiry helpers =========

    def _compute_default_expire_at(
        self, type_norm: str, payload: Dict[str, Any]
    ) -> Optional[str]:
        """
        给“可能过时”的信息一个默认 expire_at，让模型/检索能稳定区分。
        你后面如果做更强的时间解析，可以替换这一块。
        """
        now = datetime.now()

        # schedule：强制给 TTL
        if type_norm == "schedule":
            ttl = payload.get("ttl_hours")
            try:
                ttl_int = (
                    int(ttl) if ttl is not None else self.schedule_default_ttl_hours
                )
            except Exception:
                ttl_int = self.schedule_default_ttl_hours
            if ttl_int <= 0:
                return None
            return (now + timedelta(hours=ttl_int)).isoformat()

        # episodic：默认不强制过期（你想要“事件不要太旧参与检索”可以给 TTL）
        if type_norm == "episodic" and self.episodic_default_ttl_hours > 0:
            return (now + timedelta(hours=self.episodic_default_ttl_hours)).isoformat()

        return None

    def _with_common_fields(
        self,
        type_norm: str,
        payload: Dict[str, Any],
        metadata: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        now_iso = _iso_now()
        out = dict(payload or {})
        out.setdefault("schema_version", self.SCHEMA_VERSION)
        out.setdefault("status", "active")
        out.setdefault("created_at", now_iso)
        out.setdefault("last_seen_at", now_iso)
        out.setdefault("updated_at", now_iso)
        out.setdefault("evidence_count", 1)

        # meta_source
        if metadata and "source" in metadata:
            out.setdefault("meta_source", str(metadata.get("source")))

        # validity (optional)
        out.setdefault("valid_from", out.get("valid_from"))
        out.setdefault("valid_to", out.get("valid_to"))

        # expire_at：如果 payload 没给，按类型兜底
        if out.get("expire_at") in (None, "", "null"):
            exp = self._compute_default_expire_at(type_norm, out)
            if exp:
                out["expire_at"] = exp
                out.setdefault(
                    "ttl_hours",
                    out.get("ttl_hours")
                    or (
                        self.schedule_default_ttl_hours
                        if type_norm == "schedule"
                        else None
                    ),
                )

        return out

    # ========= RAG retrieval =========

    def retrieve_relevant_memories(self, query: str) -> str:
        if not self.neo4j or not query:
            print("[RAG] neo4j 或 query 为空，跳过检索")
            return ""

        print(f"[RAG] 开始检索，查询文本: {query}")

        query_vec = self._get_embedding(query)
        if not query_vec:
            print("[RAG] 生成 query embedding 失败，返回空")
            return ""

        combined_results: List[str] = []

        def add_items(prefix: str, items: List[Dict[str, Any]]):
            for item in items:
                text = item.get("text")
                score = item.get("score", 0.0)
                mid = item.get("memory_id") or ""
                exp = item.get("expire_at") or ""
                if text:
                    extra = f", expire_at={exp}" if exp else ""
                    combined_results.append(
                        f"- [{prefix}|{mid}] {text} (score: {float(score):.3f}{extra})"
                    )

        instructions = self.neo4j.vector_similarity_search(
            "instruction_vec",
            query_vec,
            top_k=5,
            min_score=0.60,
            only_active=True,
            filter_validity=True,
        )
        add_items("用户要求", instructions)

        if self.enable_episodic_recall:
            episodes = self.neo4j.vector_similarity_search(
                "episodic_vec",
                query_vec,
                top_k=5,
                min_score=0.60,
                only_active=True,
                filter_validity=True,
            )
            add_items("相关记忆", episodes)

        skills = self.neo4j.vector_similarity_search(
            "skill_vec",
            query_vec,
            top_k=3,
            min_score=0.60,
            only_active=True,
            filter_validity=True,
        )
        add_items("参考技能", skills)

        profiles = self.neo4j.vector_similarity_search(
            "profile_vec",
            query_vec,
            top_k=3,
            min_score=0.60,
            only_active=True,
            filter_validity=True,
        )
        add_items("用户档案", profiles)

        if not combined_results:
            print("[RAG] 所有索引均无有效召回")
            return ""

        result_text = "\n".join(combined_results)
        print(f"[RAG] 最终召回内容:\n{result_text}")
        return result_text

    # ========= System prompt helpers =========

    def get_system_prompt(self) -> SystemPrompt:
        rows = self.db.execute(
            "SELECT new_value FROM memory_changes ORDER BY id DESC LIMIT 1"
        )
        if rows:
            first = rows[0]
            if isinstance(first, dict):
                content = first.get("new_value") or ""
            elif isinstance(first, (list, tuple)) and len(first) > 0:
                raw = first[0]
                content = (
                    raw
                    if isinstance(raw, str)
                    else (str(raw) if raw is not None else "")
                )
            else:
                content = os.getenv("SYSTEM_PROMPT", "")
        else:
            content = os.getenv("SYSTEM_PROMPT", "")
        return SystemPrompt(content=content)

    def set_system_prompt(self, content: str):
        self.db.add_memory_change(
            "system_prompt", None, content, "update system prompt"
        )

    # ========= History retrieval =========

    def get_today_history(self, limit: int = 50) -> List[ConversationTurn]:
        tz = get_tz_offset_str()
        sql = """
            SELECT role, content
            FROM messages
            WHERE
                DATE(DATE_SUB(CONVERT_TZ(created_at, '+00:00', %s), INTERVAL 5 HOUR)) =
                DATE(DATE_SUB(CONVERT_TZ(NOW(),      '+00:00', %s), INTERVAL 5 HOUR))
            ORDER BY id ASC
            LIMIT %s
        """
        rows = self.db.execute(sql, (tz, tz, limit))

        out: List[ConversationTurn] = []
        for r in rows:
            try:
                if isinstance(r, dict):
                    role = r.get("role") or ""
                    content = r.get("content") or ""
                else:
                    role = r[0] if len(r) > 0 else ""
                    content = r[1] if len(r) > 1 else ""
            except Exception as e:
                print("[MemoryStore] Error parsing history row:", r, "Exception:", e)
                role = ""
                content = ""
            out.append(ConversationTurn(role=role, content=content))
        return out

    def get_history_since_till(
        self, fromTime: str, toTime: str, limit: int = 50
    ) -> List[ConversationTurn]:
        rows = self.db.execute(
            "SELECT role, content FROM messages WHERE CONVERT_TZ(created_at, '+00:00', %s) >= %s AND CONVERT_TZ(created_at, '+00:00', %s) <= %s ORDER BY id ASC LIMIT %s",
            (get_tz_offset_str(), fromTime, get_tz_offset_str(), toTime, limit),
        )
        out: List[ConversationTurn] = []
        for r in rows:
            try:
                if isinstance(r, dict):
                    role = r.get("role") or ""
                    content = r.get("content") or ""
                else:
                    role = r[0] if len(r) > 0 else ""
                    content = r[1] if len(r) > 1 else ""
            except Exception as e:
                print("[MemoryStore] Error parsing history row:", r, "Exception:", e)
                role = ""
                content = ""
            out.append(ConversationTurn(role=role, content=content))
        return out

    # ========= Put item with "pre-dedupe" =========

    def put_item(self, type_: str, payload: dict, metadata: Optional[dict] = None):
        """
        写入前做一次向量相似度检查：
        - >= merge_threshold：合并到旧节点（更新 text/embedding/evidence_count/last_seen_at/updated_at）
        - >= relate_threshold：新增节点，并连 RELATED_TO 边
        - 否则：新增节点
        """
        type_norm = (type_ or "").strip().lower()
        label = type_norm.capitalize()

        text_for_embedding = payload.get("text") or payload.get("content") or ""
        text_for_embedding = str(text_for_embedding).strip()

        if not text_for_embedding:
            self._put_item_sql(type_norm, payload, metadata)
            if self.neo4j:
                try:
                    node_props = self._with_common_fields(
                        type_norm, {**payload}, metadata
                    )
                    node_props["memory_id"] = self._make_memory_id(
                        type_norm, json.dumps(payload, ensure_ascii=False)
                    )
                    self.neo4j.create_memory_node(label, node_props)
                except Exception as e:
                    print(f"[MemoryStore] Neo4j sync failed(no-text): {e}")
            return

        # 通用字段补齐（对 schedule 自动补 expire_at）
        base_props = self._with_common_fields(
            type_norm, {**payload, "text": text_for_embedding}, metadata
        )

        # 1) Neo4j 侧：先找相似（同 type 索引）
        best_hit: Optional[Dict[str, Any]] = None
        related_hits: List[Dict[str, Any]] = []
        vector: List[float] = []

        if self.neo4j:
            try:
                vector = self._get_embedding(text_for_embedding)
                index_name = self._index_name_for_type(type_norm)
                if vector and index_name:
                    hits = self.neo4j.vector_similarity_search(
                        index_name,
                        vector,
                        top_k=max(self.relate_top_k, 3),
                        min_score=self.relate_threshold,
                        only_active=True,
                        filter_validity=True,
                    )
                    if hits:
                        best_hit = hits[0]
                        related_hits = hits[: self.relate_top_k]
            except Exception as e:
                print(f"[MemoryStore] pre-search failed: {e}")

        # 2) 强重复：合并更新旧节点（不新增）
        if best_hit and float(best_hit.get("score", 0.0)) >= self.merge_threshold:
            try:
                old_text = (best_hit.get("text") or "").strip()
                canonical_id = best_hit.get("memory_id") or ""
                if not canonical_id:
                    raise ValueError("best_hit missing memory_id")

                merged_text = self._merge_texts(old_text, text_for_embedding)
                merged_vec = self._get_embedding(merged_text) if merged_text else vector

                update_props: Dict[str, Any] = {
                    "text": merged_text,
                    "last_seen_at": _iso_now(),
                    "updated_at": _iso_now(),
                    "status": "active",
                }
                if merged_vec:
                    update_props["embedding"] = merged_vec

                # evidence_count += 1
                self._increment_evidence_count(label, canonical_id)

                # 更新节点
                if self.neo4j:
                    self.neo4j.update_memory_node(label, canonical_id, update_props)

                # 记录关系：这次合并的证据（可选）
                # 注意：这里不创建 DUPLICATE_OF，因为没有创建新节点
                # 如果你想保留合并“来源”，可以写 meta_merged_from=... 到 canonical

                if os.getenv("MEMORY_STORE_MERGED_SQL", "0") == "1":
                    meta2 = dict(metadata or {})
                    meta2["merged_into"] = canonical_id
                    meta2["merge_score"] = float(best_hit.get("score", 0.0))
                    self._put_item_sql(type_norm, payload, meta2)

                return
            except Exception as e:
                print(
                    f"[MemoryStore] merge-update failed, fallback to normal insert: {e}"
                )

        # 3) 非强重复：新增节点（并在中等相似时连边）
        memory_id = self._make_memory_id(type_norm, text_for_embedding)
        base_props["memory_id"] = memory_id

        # 3.1 SQL 写入（审计）
        self._put_item_sql(type_norm, payload, metadata)

        # 3.2 Neo4j 写入 + 连边
        if self.neo4j:
            try:
                node_props = dict(base_props)
                if vector:
                    node_props["embedding"] = vector

                self.neo4j.create_memory_node(label, node_props)

                # RELATED_TO（中等相似）
                if related_hits:
                    for h in related_hits:
                        try:
                            to_id = h.get("memory_id") or ""
                            score = float(h.get("score", 0.0))
                            if not to_id or to_id == memory_id:
                                continue
                            if (
                                score >= self.relate_threshold
                                and score < self.merge_threshold
                            ):
                                self.neo4j.create_relation(
                                    from_label=label,
                                    from_memory_id=memory_id,
                                    to_label=label,
                                    to_memory_id=to_id,
                                    rel_type="RELATED_TO",
                                    rel_props={
                                        "score": score,
                                        "reason": "semantic_close",
                                        "created_at": _iso_now(),
                                    },
                                )
                        except Exception as ee:
                            print(f"[MemoryStore] create relation failed: {ee}")
            except Exception as e:
                print(f"[MemoryStore] Neo4j sync failed: {e}")

    def _increment_evidence_count(self, label: str, memory_id: str):
        if not self.neo4j:
            return
        safe_label = "".join(x for x in label if x.isalnum())
        q = f"""
        MATCH (m:{safe_label} {{memory_id: $memory_id}})
        SET m.evidence_count = coalesce(m.evidence_count, 0) + 1,
            m.last_seen_at = $now,
            m.updated_at = $now
        RETURN m
        """
        try:
            self.neo4j.run_query(q, {"memory_id": memory_id, "now": _iso_now()})
        except Exception as e:
            print(f"[MemoryStore] evidence_count increment failed: {e}")

    def _put_item_sql(self, type_: str, payload: dict, metadata: Optional[dict] = None):
        try:
            insert_fn = getattr(self.db, "insert_memory_item", None)
            if callable(insert_fn):
                insert_fn(type_, payload, metadata)
            else:
                self.db.execute(
                    "INSERT INTO memory_items (type, payload, metadata, created_at) VALUES (%s, %s, %s, NOW())",
                    (
                        type_,
                        json.dumps(payload, ensure_ascii=False),
                        json.dumps(metadata or {}, ensure_ascii=False),
                    ),
                )
        except Exception as exc:
            print(f"[MemoryStore] SQL put_item failed: {exc}")

    # ========= Naive search helpers =========

    def search(
        self,
        query: str,
        type_filter: Optional[str] = None,
        time_filter: Optional[str] = None,
        k: int = 10,
    ):
        sql = "SELECT payload FROM memory_items WHERE payload LIKE %s"
        params = (f"%{query}%",)
        if type_filter:
            sql += " AND type=%s"
            params = params + (type_filter,)
        sql += " ORDER BY created_at DESC LIMIT %s"
        params = params + (k,)
        rows = self.db.execute(sql, params)
        return [r.get("payload") if isinstance(r, dict) else r[0] for r in rows]

    def get_profile(self):
        rows = self.db.execute(
            "SELECT payload FROM memory_items WHERE type=%s ORDER BY created_at DESC LIMIT 10",
            ("profile",),
        )
        return [r.get("payload") if isinstance(r, dict) else r[0] for r in rows]

    def get_instructions(self):
        rows = self.db.execute(
            "SELECT payload FROM memory_items WHERE type=%s ORDER BY created_at DESC LIMIT 50",
            ("instruction",),
        )
        return [r.get("payload") if isinstance(r, dict) else r[0] for r in rows]
