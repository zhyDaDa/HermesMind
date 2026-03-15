import os
from typing import Optional, Dict, Any, List, Union, cast, LiteralString
from neo4j import GraphDatabase, Driver, Query


class Neo4jHelper:
    _instance = None
    driver: Optional[Driver] = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(Neo4jHelper, cls).__new__(cls)
            uri = os.getenv("NEO4J_URI", "bolt://localhost:7687")
            user = os.getenv("NEO4J_USER", "neo4j")
            password = os.getenv("NEO4J_PASSWORD", "password")
            cls._database = os.getenv("NEO4J_DATABASE", "neo4j")

            try:
                cls._instance.driver = GraphDatabase.driver(uri, auth=(user, password))
                cls._instance.driver.verify_connectivity()
                print("[Neo4jHelper] Connection established.")
            except Exception as e:
                print(f"[Neo4jHelper] Connection failed: {e}")
                cls._instance.driver = None

        return cls._instance

    def close(self):
        if self.driver:
            self.driver.close()

    def run_query(
        self,
        query: Union[str, Query],
        parameters: Optional[Dict[str, Any]] = None,
        database: Optional[str] = None,
    ):
        if not self.driver:
            print("[Neo4jHelper] Driver not initialized, skipping query.")
            return []
        db = database or self._database
        q = Query(cast(LiteralString, query)) if isinstance(query, str) else query
        with self.driver.session(database=db) as session:
            result = session.run(q, parameters or {})
            return [record.data() for record in result]

    @staticmethod
    def _safe_label(label: str) -> str:
        return "".join(x for x in (label or "") if x.isalnum())

    @staticmethod
    def _safe_rel(rel_type: str) -> str:
        return (
            "".join(x for x in (rel_type or "") if (x.isalnum() or x == "_"))
            or "RELATED_TO"
        )

    # ========= Core: Node CRUD =========

    def create_memory_node(self, label: str, properties: dict):
        """
        使用 memory_id 做锚点 MERGE，写入通用字段。
        """
        if not self.driver:
            return []

        safe_label = self._safe_label(label)

        if "memory_id" not in properties or not properties["memory_id"]:
            raise ValueError("create_memory_node requires non-empty 'memory_id'")

        text_content = properties.get("text") or properties.get("content") or ""
        memory_id = properties["memory_id"]

        props_clean = {
            k: v for k, v in properties.items() if k not in ("text", "content")
        }

        cypher = f"""
        MERGE (m:{safe_label} {{memory_id: $memory_id}})
        SET m.text = $text
        SET m += $props
        RETURN m
        """
        return self.run_query(
            cypher, {"memory_id": memory_id, "text": text_content, "props": props_clean}
        )

    def update_memory_node(self, label: str, memory_id: str, properties: dict):
        if not self.driver or not memory_id:
            return []

        safe_label = self._safe_label(label)

        text_content = properties.get("text") or properties.get("content")
        props_clean = {
            k: v for k, v in properties.items() if k not in ("text", "content")
        }

        cypher = f"""
        MATCH (m:{safe_label} {{memory_id: $memory_id}})
        SET m.text = coalesce($text, m.text)
        SET m += $props
        RETURN m
        """
        return self.run_query(
            cypher, {"memory_id": memory_id, "text": text_content, "props": props_clean}
        )

    def create_relation(
        self,
        from_label: str,
        from_memory_id: str,
        to_label: str,
        to_memory_id: str,
        rel_type: str,
        rel_props: Optional[Dict[str, Any]] = None,
    ):
        if not self.driver:
            return []

        safe_from_label = self._safe_label(from_label)
        safe_to_label = self._safe_label(to_label)
        safe_rel = self._safe_rel(rel_type)

        cypher = f"""
        MATCH (a:{safe_from_label} {{memory_id: $from_id}})
        MATCH (b:{safe_to_label} {{memory_id: $to_id}})
        MERGE (a)-[r:{safe_rel}]->(b)
        SET r += $props
        RETURN r
        """
        return self.run_query(
            cypher,
            {
                "from_id": from_memory_id,
                "to_id": to_memory_id,
                "props": rel_props or {},
            },
        )

    # ========= Vector index + search =========

    def create_vector_index_if_not_exists(
        self, index_name: str, label: str, property_key: str, dimension: int = 1536
    ):
        if not self.driver:
            return
        query = f"""
        CREATE VECTOR INDEX {index_name} IF NOT EXISTS
        FOR (n:{label}) ON (n.{property_key})
        OPTIONS {{indexConfig: {{
         `vector.dimensions`: {dimension},
         `vector.similarity_function`: 'cosine'
        }}}}
        """
        self.run_query(query)

    def vector_similarity_search(
        self,
        index_name: str,
        embedding: list,
        top_k: int = 3,
        min_score: float = 0.7,
        only_active: bool = True,
        filter_validity: bool = True,
    ):
        """
        默认过滤：
        - status active
        - expire_at 未到期
        - valid_to 未过期
        """
        if not self.driver or not embedding:
            return []

        where_parts: List[str] = ["score >= $min_score"]
        if only_active:
            where_parts.append("(node.status IS NULL OR node.status = 'active')")
        if filter_validity:
            where_parts.append(
                "(node.expire_at IS NULL OR datetime(node.expire_at) >= datetime())"
            )
            where_parts.append(
                "(node[$valid_to_key] IS NULL OR datetime(node[$valid_to_key]) >= datetime())"
            )

        where_clause = " AND ".join(where_parts)

        query = f"""
        CALL db.index.vector.queryNodes($index_name, $top_k, $embedding)
        YIELD node, score
        WHERE {where_clause}
        RETURN
            node.text AS text,
            node.memory_id AS memory_id,
            node.status AS status,
            node.created_at AS created_at,
            node.last_seen_at AS last_seen_at,
            node.expire_at AS expire_at,
            node[$valid_to_key] AS valid_to,
            node.evidence_count AS evidence_count,
            score AS score
        ORDER BY score DESC
        """

        try:
            return self.run_query(
                query,
                {
                    "index_name": index_name,
                    "top_k": int(top_k),
                    "embedding": embedding,
                    "min_score": float(min_score),
                    "valid_to_key": "valid_to",
                },
            )
        except Exception as e:
            print(f"[Neo4jHelper] Vector search failed: {e}")
            return []
