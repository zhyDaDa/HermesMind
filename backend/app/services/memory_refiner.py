import json
import traceback
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Set, Tuple


def iso_now() -> str:
    return datetime.now().isoformat()


class MemoryRefiner:
    """
    记忆精炼器（schema_version=1 配套）：
    - bootstrap：补齐默认字段，保证“过期治理/检索过滤/反思判断”所需字段都存在
    - expire：对 Schedule 到期标记 expired，写 expired_at
    - merge：对 Instruction/Profile 做强相似合并（按 memory_id）
    - promote：对近期过期内容做反刍提升（写回 store.put_item + 记录 PROMOTED_TO 关系）
    - meditate：可选调用 ai_service.meditate 写入 memory_changes
    """

    LABELS = ["Instruction", "Profile", "Skill", "Episodic", "Schedule"]

    def __init__(
        self,
        store,
        llm_callable: Optional[Callable[[str], str]] = None,
        merge_threshold: float = 0.92,
        relate_min_score: float = 0.80,
        vector_top_k: int = 6,
        batch_limit: int = 200,
        debug: bool = True,
    ):
        self.store = store
        self.llm_callable = llm_callable
        self.merge_threshold = float(merge_threshold)
        self.relate_min_score = float(relate_min_score)
        self.vector_top_k = int(vector_top_k)
        self.batch_limit = int(batch_limit)
        self.debug = bool(debug)

    def run(
        self,
        do_expire: bool = True,
        do_merge: bool = True,
        do_promote: bool = True,
        promote_hours: int = 72,
        do_meditate: bool = False,
        fromTime: Optional[str] = None,
        toTime: Optional[str] = None,
        do_bootstrap: bool = True,
    ) -> Dict[str, Any]:
        stats: Dict[str, Any] = {
            "ok": True,
            "bootstrap": {"attempted": False, "updated": {}, "error": None},
            "expire": {"attempted": False, "expired_count": 0, "error": None},
            "merge": {"attempted": False, "labels": {}, "total_merged_pairs": 0, "error": None},
            "promote": {"attempted": False, "promoted_count": 0, "error": None},
            "meditate": {"attempted": False, "reflection": None, "error": None},
            "started_at": iso_now(),
            "finished_at": None,
        }

        self._log("\n[Refiner] ===== run() start =====")
        self._log(
            f"[Refiner] params: bootstrap={do_bootstrap}, expire={do_expire}, merge={do_merge}, "
            f"promote={do_promote}, promote_hours={promote_hours}, meditate={do_meditate}, "
            f"fromTime={fromTime}, toTime={toTime}"
        )

        if not getattr(self.store, "neo4j", None):
            self._log("[Refiner][WARN] store.neo4j is None. Graph ops skipped.")
        if not getattr(self.store, "db", None):
            self._log("[Refiner][WARN] store.db is None. meditate may fail.")

        # 0) bootstrap
        if do_bootstrap and getattr(self.store, "neo4j", None):
            stats["bootstrap"]["attempted"] = True
            try:
                updated = self.bootstrap_defaults()
                stats["bootstrap"]["updated"] = updated
            except Exception as e:
                stats["bootstrap"]["error"] = str(e)
                self._log("[Refiner][ERROR] bootstrap_defaults failed:", e)
                self._log(traceback.format_exc())

        # 1) expire
        if do_expire:
            stats["expire"]["attempted"] = True
            try:
                expired_cnt = self.expire_schedules()
                stats["expire"]["expired_count"] = expired_cnt
            except Exception as e:
                stats["expire"]["error"] = str(e)
                self._log("[Refiner][ERROR] expire_schedules failed:", e)
                self._log(traceback.format_exc())

        # 2) merge
        if do_merge:
            stats["merge"]["attempted"] = True
            try:
                total = 0
                m1 = self.merge_duplicates_for_label("Instruction", index_name="instruction_vec")
                stats["merge"]["labels"]["Instruction"] = m1
                total += m1

                m2 = self.merge_duplicates_for_label("Profile", index_name="profile_vec")
                stats["merge"]["labels"]["Profile"] = m2
                total += m2

                stats["merge"]["total_merged_pairs"] = total
            except Exception as e:
                stats["merge"]["error"] = str(e)
                self._log("[Refiner][ERROR] merge step failed:", e)
                self._log(traceback.format_exc())

        # 3) promote
        if do_promote:
            stats["promote"]["attempted"] = True
            try:
                promoted = self.promote_from_expired(hours=int(promote_hours))
                stats["promote"]["promoted_count"] = promoted
            except Exception as e:
                stats["promote"]["error"] = str(e)
                self._log("[Refiner][ERROR] promote step failed:", e)
                self._log(traceback.format_exc())

        # 4) meditate
        if do_meditate:
            stats["meditate"]["attempted"] = True
            try:
                reflection = self._run_meditate(fromTime=fromTime, toTime=toTime)
                stats["meditate"]["reflection"] = reflection
            except Exception as e:
                stats["meditate"]["error"] = str(e)
                self._log("[Refiner][ERROR] meditate failed:", e)
                self._log(traceback.format_exc())

        stats["finished_at"] = iso_now()
        self._log("[Refiner] ===== run() end =====\n")
        return stats

    # -------------------------
    # bootstrap
    # -------------------------

    def bootstrap_defaults(self) -> Dict[str, int]:
        """
        保证 schema_version=1 下，所有 label 都具备关键字段，避免你后续模型/检索/反思无法判断过期。
        特别是 Schedule：必须有 expire_at（没有就用 created_at + ttl_hours/default_ttl）
        """
        if not getattr(self.store, "neo4j", None):
            return {}

        self._log("[Refiner] bootstrap_defaults: start")
        updated: Dict[str, int] = {}

        for lab in self.LABELS:
            safe_lab = "".join(x for x in lab if x.isalnum())
            try:
                # status
                q1 = f"""
                MATCH (n:{safe_lab})
                WHERE n.status IS NULL
                SET n.status = 'active', n.updated_at = toString(datetime())
                RETURN count(n) AS cnt
                """
                r1 = self.store.neo4j.run_query(q1, {}) or []
                updated[f"{lab}.status"] = int(r1[0].get("cnt", 0)) if r1 else 0

                # schema_version
                qsv = f"""
                MATCH (n:{safe_lab})
                WHERE n.schema_version IS NULL
                SET n.schema_version = 1, n.updated_at = toString(datetime())
                RETURN count(n) AS cnt
                """
                rsv = self.store.neo4j.run_query(qsv, {}) or []
                updated[f"{lab}.schema_version"] = int(rsv[0].get("cnt", 0)) if rsv else 0

                # evidence_count
                q2 = f"""
                MATCH (n:{safe_lab})
                WHERE n.evidence_count IS NULL
                SET n.evidence_count = 1, n.updated_at = toString(datetime())
                RETURN count(n) AS cnt
                """
                r2 = self.store.neo4j.run_query(q2, {}) or []
                updated[f"{lab}.evidence_count"] = int(r2[0].get("cnt", 0)) if r2 else 0

                # created_at
                q3 = f"""
                MATCH (n:{safe_lab})
                WHERE n.created_at IS NULL
                SET n.created_at = toString(datetime()), n.updated_at = toString(datetime())
                RETURN count(n) AS cnt
                """
                r3 = self.store.neo4j.run_query(q3, {}) or []
                updated[f"{lab}.created_at"] = int(r3[0].get("cnt", 0)) if r3 else 0

                # last_seen_at
                q4 = f"""
                MATCH (n:{safe_lab})
                WHERE n.last_seen_at IS NULL
                SET n.last_seen_at = toString(datetime()), n.updated_at = toString(datetime())
                RETURN count(n) AS cnt
                """
                r4 = self.store.neo4j.run_query(q4, {}) or []
                updated[f"{lab}.last_seen_at"] = int(r4[0].get("cnt", 0)) if r4 else 0

                # updated_at
                qu = f"""
                MATCH (n:{safe_lab})
                WHERE n.updated_at IS NULL
                SET n.updated_at = toString(datetime())
                RETURN count(n) AS cnt
                """
                ru = self.store.neo4j.run_query(qu, {}) or []
                updated[f"{lab}.updated_at"] = int(ru[0].get("cnt", 0)) if ru else 0

                # Schedule: expire_at 必须有（没有就用 ttl_hours 或默认 72h）
                if lab == "Schedule":
                    default_ttl = int(getattr(self.store, "schedule_default_ttl_hours", 72))
                    qexp = f"""
                    MATCH (n:Schedule)
                    WHERE (n.expire_at IS NULL OR n.expire_at = '')
                    WITH n, coalesce(n.ttl_hours, {default_ttl}) AS ttl
                    SET n.expire_at = toString(datetime(n.created_at) + duration({{hours: ttl}})),
                        n.ttl_hours = ttl,
                        n.updated_at = toString(datetime())
                    RETURN count(n) AS cnt
                    """
                    rexp = self.store.neo4j.run_query(qexp, {}) or []
                    updated["Schedule.expire_at"] = int(rexp[0].get("cnt", 0)) if rexp else 0

            except Exception as e:
                self._log(f"[Refiner][WARN] bootstrap for {lab} failed:", e)
                self._log(traceback.format_exc())

        self._log(f"[Refiner] bootstrap_defaults: updated={updated}")
        return updated

    # -------------------------
    # expire
    # -------------------------

    def expire_schedules(self) -> int:
        """
        修复你报的语法错误点：
        - datetime().toString() 错
        - 正确是 toString(datetime())
        """
        if not getattr(self.store, "neo4j", None):
            self._log("[Refiner] expire_schedules skipped: store.neo4j is None")
            return 0

        self._log("[Refiner] expire_schedules: start")

        q = """
        MATCH (s:Schedule)
        WHERE s.expire_at IS NOT NULL
          AND (s.status IS NULL OR s.status = 'active')
          AND datetime(s.expire_at) < datetime()
        SET s.status = 'expired',
            s.expired_at = toString(datetime()),
            s.updated_at = toString(datetime())
        RETURN count(s) AS cnt
        """
        res = self.store.neo4j.run_query(q, {}) or []
        cnt = int(res[0].get("cnt", 0)) if res else 0
        self._log(f"[Refiner] expire_schedules: expired cnt={cnt}")
        return cnt

    # -------------------------
    # merge (memory_id based)
    # -------------------------

    def merge_duplicates_for_label(self, label: str, index_name: str) -> int:
        if not getattr(self.store, "neo4j", None):
            self._log(f"[Refiner] merge_duplicates_for_label({label}) skipped: store.neo4j is None")
            return 0

        self._log(f"\n[Refiner] merge_duplicates_for_label({label}): start (index={index_name})")

        nodes = self._fetch_nodes_with_embedding(label, limit=self.batch_limit)
        self._log(f"[Refiner] {label}: fetched nodes with embedding = {len(nodes)}")

        if not nodes:
            return 0

        processed: Set[str] = set()
        merged_pairs = 0

        for n in nodes:
            try:
                mid = n.get("memory_id")
                if not mid or mid in processed:
                    continue

                emb = n.get("embedding")
                if not emb:
                    continue

                hits = self._vector_query(index_name=index_name, embedding=emb)
                best = None
                for h in hits:
                    hid = h.get("memory_id")
                    if not hid or hid == mid:
                        continue
                    score = float(h.get("score", 0.0) or 0.0)
                    if score >= self.merge_threshold:
                        best = h
                        break

                if not best:
                    continue

                score = float(best.get("score", 0.0) or 0.0)
                mid2 = best.get("memory_id")
                if not mid2 or mid2 in processed:
                    continue

                canonical_id, dup_id = self._pick_canonical(mid, mid2, node_a=n, node_b=best)
                if canonical_id == dup_id:
                    continue

                canonical_text = self._get_text_by_memory_id(label, canonical_id)
                dup_text = self._get_text_by_memory_id(label, dup_id)

                self._log(f"[Refiner] {label}: merge dup={dup_id} -> canonical={canonical_id} (score={score:.3f})")
                self._log(f"[Refiner]   canonical_text={canonical_text}")
                self._log(f"[Refiner]   dup_text={dup_text}")

                merged_text = self._merge_two_texts(canonical_text, dup_text)

                new_emb = []
                try:
                    new_emb = self.store._get_embedding(merged_text)
                except Exception as ee:
                    self._log("[Refiner][WARN] recompute embedding failed:", ee)
                    self._log(traceback.format_exc())

                self._update_node_by_memory_id(
                    label,
                    canonical_id,
                    props={
                        "text": merged_text,
                        "embedding": new_emb if new_emb else None,
                        "last_seen_at": iso_now(),
                        "updated_at": iso_now(),
                        "status": "active",
                    },
                    inc_evidence=True,
                )

                self._update_node_by_memory_id(
                    label,
                    dup_id,
                    props={
                        "status": "merged",
                        "merged_into": canonical_id,
                        "merged_at": iso_now(),
                        "updated_at": iso_now(),
                    },
                    inc_evidence=False,
                )

                # 关系边：DUPLICATE_OF
                try:
                    self.store.neo4j.create_relation(
                        from_label=label,
                        from_memory_id=dup_id,
                        to_label=label,
                        to_memory_id=canonical_id,
                        rel_type="DUPLICATE_OF",
                        rel_props={"score": float(score), "created_at": iso_now()},
                    )
                except Exception as re:
                    self._log("[Refiner][WARN] create DUPLICATE_OF failed:", re)

                processed.add(canonical_id)
                processed.add(dup_id)
                merged_pairs += 1

            except Exception as e:
                self._log(f"[Refiner][ERROR] merge loop error ({label}):", e)
                self._log(traceback.format_exc())

        self._log(f"[Refiner] merge_duplicates_for_label({label}): merged_pairs={merged_pairs}")
        return merged_pairs

    # -------------------------
    # promote
    # -------------------------

    def promote_from_expired(self, hours: int = 72) -> int:
        if not getattr(self.store, "neo4j", None):
            self._log("[Refiner] promote_from_expired skipped: store.neo4j is None")
            return 0
        if not self.llm_callable:
            self._log("[Refiner] promote_from_expired skipped: llm_callable is None")
            return 0

        since = datetime.now() - timedelta(hours=int(hours))
        since_iso = since.isoformat()

        self._log(f"\n[Refiner] promote_from_expired: start (since={since_iso})")

        expired_items: List[Dict[str, Any]] = []
        expired_items += self._fetch_expired_nodes("Schedule", since_iso, limit=80)
        expired_items += self._fetch_expired_nodes("Episodic", since_iso, limit=80)

        self._log(f"[Refiner] promote_from_expired: expired_items={len(expired_items)}")

        promoted = 0
        for item in expired_items:
            try:
                label = item.get("label")
                mid = item.get("memory_id")
                text = (item.get("text") or "").strip()
                if not text or not mid:
                    continue

                self._log(f"[Refiner] promote source: label={label}, memory_id={mid}, text={text}")

                candidates = self._llm_promote_candidates(text=text, label=str(label))
                self._log(f"[Refiner] promote: candidates={candidates}")

                for c in (candidates or [])[:2]:
                    ctype = (c.get("type") or "").strip().lower()
                    ctext = (c.get("text") or "").strip()
                    conf = float(c.get("confidence", 0.0) or 0.0)

                    if ctype not in ("profile", "instruction"):
                        continue
                    if not ctext or conf < 0.6:
                        self._log(f"[Refiner] promote DROP: type={ctype}, conf={conf}, text={ctext}")
                        continue

                    self._log(f"[Refiner] promote ACCEPT: type={ctype}, conf={conf}, text={ctext}")

                    # 写回 store
                    self.store.put_item(
                        ctype,
                        {"text": ctext},
                        metadata={
                            "source": "refiner_promotion",
                            "from_label": label,
                            "from_memory_id": mid,
                            "confidence": conf,
                        },
                    )
                    promoted += 1

                    # 可选：PROMOTED_TO 关系（如果你想追踪来源）
                    try:
                        to_label = ctype.capitalize()
                        to_mid = self.store._make_memory_id(ctype, ctext)
                        self.store.neo4j.create_relation(
                            from_label=str(label),
                            from_memory_id=mid,
                            to_label=to_label,
                            to_memory_id=to_mid,
                            rel_type="PROMOTED_TO",
                            rel_props={"confidence": conf, "created_at": iso_now()},
                        )
                    except Exception as pe:
                        self._log("[Refiner][WARN] create PROMOTED_TO failed:", pe)

            except Exception as e:
                self._log("[Refiner][ERROR] promote loop error:", e)
                self._log(traceback.format_exc())

        self._log(f"[Refiner] promote_from_expired: promoted={promoted}")
        return promoted

    # -------------------------
    # meditate integration
    # -------------------------

    def _run_meditate(self, fromTime: Optional[str], toTime: Optional[str]) -> Optional[str]:
        if not getattr(self.store, "db", None):
            raise RuntimeError("store.db is None, cannot run meditate")

        self._log("\n[Refiner] meditate integration: start")
        from app.services.ai_service import AIService  # lazy import

        ai_service = AIService(self.store.db)

        try:
            if fromTime and toTime:
                reflection = ai_service.meditate(fromTime, toTime)
            else:
                reflection = ai_service.meditate()
            self._log(f"[Refiner] meditate reflection={reflection}")
            return reflection
        except Exception as e:
            self._log("[Refiner][ERROR] meditate integration failed:", e)
            self._log(traceback.format_exc())
            return None

    # -------------------------
    # Neo4j helpers (memory_id based)
    # -------------------------

    def _fetch_nodes_with_embedding(self, label: str, limit: int) -> List[Dict[str, Any]]:
        q = f"""
        MATCH (n:{label})
        WHERE (n.status IS NULL OR n.status = 'active')
          AND n.embedding IS NOT NULL
          AND (n.expire_at IS NULL OR datetime(n.expire_at) >= datetime())
          AND (n.valid_to  IS NULL OR datetime(n.valid_to)  >= datetime())
        RETURN n.memory_id AS memory_id,
               n.text AS text,
               n.embedding AS embedding,
               n.created_at AS created_at,
               n.evidence_count AS evidence_count
        LIMIT $limit
        """
        try:
            return self.store.neo4j.run_query(q, {"limit": int(limit)}) or []
        except Exception as e:
            self._log(f"[Refiner][ERROR] _fetch_nodes_with_embedding({label}) failed:", e)
            self._log(traceback.format_exc())
            return []

    def _vector_query(self, index_name: str, embedding: List[float]) -> List[Dict[str, Any]]:
        q = """
        CALL db.index.vector.queryNodes($index_name, $top_k, $embedding)
        YIELD node, score
        WHERE score >= $min_score
          AND (node.status IS NULL OR node.status = 'active')
          AND (node.expire_at IS NULL OR datetime(node.expire_at) >= datetime())
          AND (node.valid_to  IS NULL OR datetime(node.valid_to)  >= datetime())
        RETURN node.memory_id AS memory_id,
               node.text AS text,
               node.created_at AS created_at,
               node.evidence_count AS evidence_count,
               score AS score
        ORDER BY score DESC
        """
        try:
            return (
                self.store.neo4j.run_query(
                    q,
                    {
                        "index_name": index_name,
                        "top_k": int(self.vector_top_k),
                        "embedding": embedding,
                        "min_score": float(self.relate_min_score),
                    },
                )
                or []
            )
        except Exception as e:
            self._log("[Refiner][ERROR] _vector_query failed:", e)
            self._log(traceback.format_exc())
            return []

    def _get_text_by_memory_id(self, label: str, memory_id: str) -> str:
        q = f"""
        MATCH (n:{label} {{memory_id: $mid}})
        RETURN n.text AS text
        LIMIT 1
        """
        try:
            res = self.store.neo4j.run_query(q, {"mid": memory_id}) or []
            return (res[0].get("text") or "") if res else ""
        except Exception as e:
            self._log("[Refiner][ERROR] _get_text_by_memory_id failed:", e)
            self._log(traceback.format_exc())
            return ""

    def _update_node_by_memory_id(self, label: str, memory_id: str, props: Dict[str, Any], inc_evidence: bool):
        clean_props = {k: v for k, v in (props or {}).items() if v is not None}

        if inc_evidence:
            q = f"""
            MATCH (n:{label} {{memory_id: $mid}})
            SET n += $props,
                n.evidence_count = coalesce(n.evidence_count, 0) + 1
            RETURN n.memory_id AS mid
            """
        else:
            q = f"""
            MATCH (n:{label} {{memory_id: $mid}})
            SET n += $props
            RETURN n.memory_id AS mid
            """
        try:
            self.store.neo4j.run_query(q, {"mid": memory_id, "props": clean_props})
        except Exception as e:
            self._log("[Refiner][ERROR] _update_node_by_memory_id failed:", e)
            self._log(traceback.format_exc())

    def _fetch_expired_nodes(self, label: str, since_iso: str, limit: int) -> List[Dict[str, Any]]:
        q = f"""
        MATCH (n:{label})
        WHERE n.status = 'expired'
          AND n.expired_at IS NOT NULL
          AND datetime(n.expired_at) >= datetime($since)
        RETURN '{label}' AS label,
               n.memory_id AS memory_id,
               n.text AS text,
               n.expired_at AS expired_at
        ORDER BY datetime(n.expired_at) DESC
        LIMIT $limit
        """
        try:
            return self.store.neo4j.run_query(q, {"since": since_iso, "limit": int(limit)}) or []
        except Exception as e:
            self._log(f"[Refiner][WARN] _fetch_expired_nodes failed ({label}):", e)
            self._log(traceback.format_exc())
            return []

    def _pick_canonical(self, id_a: str, id_b: str, node_a: Dict[str, Any], node_b: Dict[str, Any]) -> Tuple[str, str]:
        def _parse_dt(x: Any) -> Optional[datetime]:
            if not x:
                return None
            try:
                return datetime.fromisoformat(str(x).replace("Z", "+00:00"))
            except Exception:
                return None

        da = _parse_dt(node_a.get("created_at"))
        db = _parse_dt(node_b.get("created_at"))

        if da and db:
            if da <= db:
                return id_a, id_b
            return id_b, id_a

        ea = int(node_a.get("evidence_count") or 1)
        eb = int(node_b.get("evidence_count") or 1)
        if eb > ea:
            return id_b, id_a
        return id_a, id_b

    # -------------------------
    # LLM / text utils
    # -------------------------

    def _merge_two_texts(self, a: str, b: str) -> str:
        a = (a or "").strip()
        b = (b or "").strip()
        if not a:
            return b
        if not b:
            return a
        if a == b:
            return a

        # 优先复用 store 的 merge（它可能有 merge_client）
        try:
            merged = self.store._merge_texts(a, b)
            if merged:
                return merged
        except Exception:
            pass

        if self.llm_callable:
            prompt = (
                "你是记忆精炼器。把两条表达相同/高度相似的中文记忆合并成【一句】更干净、更客观的陈述。\n"
                "要求：只输出一句话，不要解释，不要编号，不要Markdown。\n\n"
                f"记忆A：{a}\n"
                f"记忆B：{b}\n"
                "合并后一句话："
            )
            try:
                resp = self.llm_callable(prompt)
                merged = self._strip_code_fence((resp or "").strip())
                if merged:
                    return merged
            except Exception as e:
                self._log("[Refiner][WARN] _merge_two_texts llm failed:", e)

        long_, short_ = (a, b) if len(a) >= len(b) else (b, a)
        if short_ in long_:
            return long_
        return f"{long_}；补充：{short_}"[:180]

    def _llm_promote_candidates(self, text: str, label: str) -> List[Dict[str, Any]]:
        prompt = (
            "你是记忆反刍精炼器。给你一条【一次性/可能过期】的记忆，请判断它是否能抽象为长期有用的信息。\n"
            "输出要求：只输出合法 JSON 数组，不要 Markdown，不要解释。\n"
            '每个元素格式：{"type":"profile|instruction","text":"...","confidence":0.xx}\n'
            "规则：\n"
            "1) 必须非常保守：不确定就不要输出；或用“曾经/可能/倾向”这种弱断言。\n"
            "2) 最多输出 2 条。\n"
            "3) 不要把一次性计划写成长期习惯（除非文本本身明确是长期规则）。\n\n"
            f"原记忆(label={label})：{text}\n"
            "输出 JSON："
        )
        if not self.llm_callable:
            print("[Refiner][WARN] _llm_promote_candidates skipped: llm_callable is None")
            return []
        
        resp = self.llm_callable(prompt)
        cleaned = self._strip_code_fence((resp or "").strip())

        try:
            data = json.loads(cleaned) if cleaned else []
            if not isinstance(data, list):
                return []
            out = []
            for x in data:
                if isinstance(x, dict):
                    out.append(
                        {
                            "type": x.get("type"),
                            "text": x.get("text"),
                            "confidence": x.get("confidence", 0.0),
                        }
                    )
            return out
        except Exception:
            self._log("[Refiner][WARN] promote JSON parse failed. raw=", cleaned)
            self._log(traceback.format_exc())
            return []

    @staticmethod
    def _strip_code_fence(text: str) -> str:
        t = (text or "").strip()
        if t.startswith("```"):
            lines = t.split("\n")
            lines = [l for l in lines if not l.strip().startswith("```")]
            t = "\n".join(lines).strip()
        return t

    def _log(self, *args):
        if self.debug:
            try:
                print(*args)
            except Exception:
                pass
