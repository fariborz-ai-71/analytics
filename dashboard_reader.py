




from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
except Exception:
    pass

try:
    from pymongo import MongoClient, ASCENDING, DESCENDING
except Exception:
    MongoClient = None
    ASCENDING = 1
    DESCENDING = -1






DASHBOARD_TS_FIELD = "event_ts"


def _get_mongo_uri() -> str:
    return (
        os.getenv("MONGO_DASHBOARD_URI", "").strip()
        or os.getenv("MONGO_URI", "").strip()
        or os.getenv("MONGODB_URI", "").strip()
        or os.getenv("MONGO_URL", "").strip()
    )


def _safe_limit(limit: int, default: int = 10, max_limit: int = 50) -> int:
    try:
        limit = int(limit)
    except Exception:
        return default

    if limit < 1:
        return default

    return min(limit, max_limit)


class DashboardReader:
    def __init__(self) -> None:
        self.mongo_uri = _get_mongo_uri()
        self.db_name = os.getenv("MONGO_DB_DASHBOARD", "atrass_ai_dashboard").strip()
        self.collection_name = os.getenv("MONGO_DASHBOARD_COLLECTION", "dashboard_ai").strip()

        self.client = None
        self.db = None
        self.collection = None

        if self.mongo_uri and MongoClient:
            self.client = MongoClient(
                self.mongo_uri,
                serverSelectionTimeoutMS=2000,
                connectTimeoutMS=2000,
                socketTimeoutMS=3000,
            )
            self.db = self.client[self.db_name]
            self.collection = self.db[self.collection_name]

    def _is_ready(self) -> bool:
        return self.collection is not None

    def ensure_indexes(self) -> None:
        if not self._is_ready():
            return

        self.collection.create_index(
            [("type", ASCENDING), ("component", ASCENDING), (DASHBOARD_TS_FIELD, DESCENDING)],
            name="idx_dashboard_component_logs",
            background=True,
        )
        self.collection.create_index(
            [(DASHBOARD_TS_FIELD, DESCENDING)],
            name="idx_dashboard_event_ts",
            background=True,
        )
        self.collection.create_index(
            [("user_id", ASCENDING), (DASHBOARD_TS_FIELD, DESCENDING)],
            name="idx_dashboard_user_event_ts",
            background=True,
        )
        self.collection.create_index(
            [("query", ASCENDING)],
            name="idx_dashboard_query",
            background=True,
        )
        self.collection.create_index(
            [("matched_product_id", ASCENDING)],
            name="idx_dashboard_matched_product_id",
            background=True,
        )
        self.collection.create_index(
            [("product_id", ASCENDING)],
            name="idx_dashboard_product_id",
            background=True,
        )

    def _build_match(
        self,
        from_ts: Optional[int] = None,
        to_ts: Optional[int] = None,
        event_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        match: Dict[str, Any] = {}

        if event_type:
            match["type"] = event_type

        ts_filter: Dict[str, Any] = {}

        if from_ts is not None:
            ts_filter["$gte"] = int(from_ts)

        if to_ts is not None:
            ts_filter["$lte"] = int(to_ts)

        if ts_filter:
            match[DASHBOARD_TS_FIELD] = ts_filter

        return match

    def _events_by_type(self, match: Dict[str, Any]) -> Dict[str, int]:
        pipeline = [
            {"$match": match},
            {
                "$group": {
                    "_id": "$type",
                    "count": {"$sum": 1},
                }
            },
            {"$sort": {"count": -1}},
        ]

        rows = list(self.collection.aggregate(pipeline))
        return {
            str(row["_id"]): int(row["count"])
            for row in rows
            if row.get("_id")
        }

    def _distinct_count(self, field: str, match: Dict[str, Any]) -> int:
        query = dict(match)
        query[field] = {"$exists": True, "$nin": [None, ""]}

        try:
            return len(self.collection.distinct(field, query))
        except Exception:
            return 0

    def _top_search_queries(
        self,
        match: Dict[str, Any],
        limit: int,
    ) -> List[Dict[str, Any]]:
        search_match = dict(match)
        search_match.update(
            {
                "type": "search",
                "query": {"$exists": True, "$nin": [None, ""]},
            }
        )

        pipeline = [
            {"$match": search_match},
            {
                "$group": {
                    "_id": {
                        "query": "$query",
                        "normalized_query": "$normalized_query",
                        "corrected_query": "$corrected_query",
                    },
                    "count": {"$sum": 1},
                    "last_event_ts": {"$max": f"${DASHBOARD_TS_FIELD}"},
                }
            },
            {"$sort": {"count": -1, "last_event_ts": -1}},
            {"$limit": limit},
        ]

        rows = list(self.collection.aggregate(pipeline))

        return [
            {
                "query": row["_id"].get("query"),
                "normalized_query": row["_id"].get("normalized_query"),
                "corrected_query": row["_id"].get("corrected_query"),
                "count": int(row.get("count", 0)),
                "last_event_ts": row.get("last_event_ts"),
            }
            for row in rows
        ]

    def _zero_result_searches(
        self,
        match: Dict[str, Any],
        limit: int,
    ) -> List[Dict[str, Any]]:
        search_match = dict(match)
        search_match.update(
            {
                "type": "search",
                "query": {"$exists": True, "$nin": [None, ""]},
                "$expr": {
                    "$eq": [
                        {"$size": {"$ifNull": ["$result_ids", []]}},
                        0,
                    ]
                },
            }
        )

        pipeline = [
            {"$match": search_match},
            {
                "$group": {
                    "_id": "$query",
                    "count": {"$sum": 1},
                    "last_event_ts": {"$max": f"${DASHBOARD_TS_FIELD}"},
                }
            },
            {"$sort": {"count": -1, "last_event_ts": -1}},
            {"$limit": limit},
        ]

        rows = list(self.collection.aggregate(pipeline))

        return [
            {
                "query": row["_id"],
                "count": int(row.get("count", 0)),
                "last_event_ts": row.get("last_event_ts"),
            }
            for row in rows
        ]

    def _zero_result_search_count(self, match: Dict[str, Any]) -> int:
        search_match = dict(match)
        search_match.update(
            {
                "type": "search",
                "$expr": {
                    "$eq": [
                        {"$size": {"$ifNull": ["$result_ids", []]}},
                        0,
                    ]
                },
            }
        )

        return int(self.collection.count_documents(search_match))

    def _top_array_values(
        self,
        match: Dict[str, Any],
        event_type: str,
        array_field: str,
        limit: int,
    ) -> List[Dict[str, Any]]:
        item_match = dict(match)
        item_match.update(
            {
                "type": event_type,
                array_field: {"$exists": True, "$ne": []},
            }
        )

        pipeline = [
            {"$match": item_match},
            {"$unwind": f"${array_field}"},
            {
                "$group": {
                    "_id": f"${array_field}",
                    "count": {"$sum": 1},
                    "last_event_ts": {"$max": f"${DASHBOARD_TS_FIELD}"},
                }
            },
            {"$sort": {"count": -1, "last_event_ts": -1}},
            {"$limit": limit},
        ]

        rows = list(self.collection.aggregate(pipeline))

        return [
            {
                "id": str(row["_id"]),
                "count": int(row.get("count", 0)),
                "last_event_ts": row.get("last_event_ts"),
            }
            for row in rows
            if row.get("_id") is not None
        ]

    def _top_scalar_values(
        self,
        match: Dict[str, Any],
        event_type: str,
        field: str,
        limit: int,
    ) -> List[Dict[str, Any]]:
        item_match = dict(match)
        item_match.update(
            {
                "type": event_type,
                field: {"$exists": True, "$nin": [None, ""]},
            }
        )

        pipeline = [
            {"$match": item_match},
            {
                "$group": {
                    "_id": f"${field}",
                    "count": {"$sum": 1},
                    "last_event_ts": {"$max": f"${DASHBOARD_TS_FIELD}"},
                }
            },
            {"$sort": {"count": -1, "last_event_ts": -1}},
            {"$limit": limit},
        ]

        rows = list(self.collection.aggregate(pipeline))

        return [
            {
                "id": str(row["_id"]),
                "count": int(row.get("count", 0)),
                "last_event_ts": row.get("last_event_ts"),
            }
            for row in rows
            if row.get("_id") is not None
        ]

    def _first_event_ts(self, match: Dict[str, Any]) -> Optional[int]:
        pipeline = [
            {"$match": match},
            {
                "$group": {
                    "_id": None,
                    "first_event_ts": {"$min": f"${DASHBOARD_TS_FIELD}"},
                }
            },
        ]

        rows = list(self.collection.aggregate(pipeline))
        if not rows:
            return None

        return rows[0].get("first_event_ts")

    def _last_event_ts(self, match: Dict[str, Any]) -> Optional[int]:
        pipeline = [
            {"$match": match},
            {
                "$group": {
                    "_id": None,
                    "last_event_ts": {"$max": f"${DASHBOARD_TS_FIELD}"},
                }
            },
        ]

        rows = list(self.collection.aggregate(pipeline))
        if not rows:
            return None

        return rows[0].get("last_event_ts")

    def _first_id_from_rows(self, rows: List[Dict[str, Any]]) -> Optional[str]:
        if not rows:
            return None

        value = rows[0].get("id")
        if value is None:
            return None

        return str(value)

    def _first_query_from_rows(self, rows: List[Dict[str, Any]]) -> Optional[str]:
        if not rows:
            return None

        row = rows[0] or {}

        # برای داشبورد، query اصلی کاربر باید اولویت داشته باشد.
        # corrected_query فقط برای تحلیل typo خوب است، نه برای نمایش top_query.
        # مثال: samsung نباید در UI به «سشپسعدل» تبدیل شود.
        for key in ("query", "corrected_query", "normalized_query"):
            safe_value = self._safe_display_text(row.get(key))
            if safe_value:
                return safe_value

        return None

    def _sanitize_event(self, doc: Dict[str, Any]) -> Dict[str, Any]:
        blocked_fields = {
            "_id",
            "seller_id",
            "seller_ids",
            "raw_seller_id",
            "email",
            "phone",
            "mobile",
            "password",
            "token",
            "access_token",
            "refresh_token",
            "api_key",
            "x_api_key",
        }

        clean: Dict[str, Any] = {}

        for key, value in doc.items():
            if key in blocked_fields:
                continue

            if isinstance(value, list) and len(value) > 30:
                clean[key] = value[:30]
            else:
                clean[key] = value

        clean["mongo_id"] = str(doc.get("_id"))
        return clean

    def latest_events(
        self,
        from_ts: Optional[int] = None,
        to_ts: Optional[int] = None,
        event_type: Optional[str] = None,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        if not self._is_ready():
            return []

        limit = _safe_limit(limit, default=20, max_limit=100)

        match = self._build_match(
            from_ts=from_ts,
            to_ts=to_ts,
            event_type=event_type,
        )

        cursor = (
            self.collection.find(match)
            .sort(DASHBOARD_TS_FIELD, DESCENDING)
            .limit(limit)
        )

        return [self._sanitize_event(doc) for doc in cursor]



    def summary(
        self,
        from_ts: Optional[int] = None,
        to_ts: Optional[int] = None,
        limit: int = 10,
    ) -> Dict[str, Any]:
        limit = _safe_limit(limit, default=10, max_limit=50)

        if not self._is_ready():
            return {
                "status": "disabled",
                "reason": "dashboard Mongo is not configured",
                "dashboard_db": self.db_name,
                "dashboard_collection": self.collection_name,
            }

        match = self._build_match(from_ts=from_ts, to_ts=to_ts)

        total_events = self.collection.count_documents(match)
        events_by_type = self._events_by_type(match)

        return {
            "status": "ok",
            "dashboard_db": self.db_name,
            "dashboard_collection": self.collection_name,
            "time_field": DASHBOARD_TS_FIELD,
            "filters": {
                "from_ts": from_ts,
                "to_ts": to_ts,
                "limit": limit,
            },
            "totals": {
                "events": int(total_events),
                "unique_users": self._distinct_count("user_id", match),
                "unique_sessions": self._distinct_count("session_id", match),
            },
            "events_by_type": events_by_type,
            "top_search_queries": self._top_search_queries(match, limit),
            "zero_result_searches": self._zero_result_searches(match, limit),
            "top_recommended_product_ids": self._top_array_values(
                match=match,
                event_type="recommendation",
                array_field="recommended_product_ids",
                limit=limit,
            ),
            "top_seller_matched_product_ids": self._top_scalar_values(
                match=match,
                event_type="seller_match",
                field="matched_product_id",
                limit=limit,
            ),
            "top_seller_refs": self._top_array_values(
                match=match,
                event_type="seller_match",
                array_field="seller_refs",
                limit=limit,
            ),
            "top_review_product_ids": self._top_scalar_values(
                match=match,
                event_type="review",
                field="product_id",
                limit=limit,
            ),
            "latest_events": self.latest_events(
                from_ts=from_ts,
                to_ts=to_ts,
                limit=limit,
            ),
        }

    def kpis(
        self,
        from_ts: Optional[int] = None,
        to_ts: Optional[int] = None,
    ) -> Dict[str, Any]:
        if not self._is_ready():
            return {
                "status": "disabled",
                "reason": "dashboard Mongo is not configured",
                "dashboard_db": self.db_name,
                "dashboard_collection": self.collection_name,
            }

        match = self._build_match(
            from_ts=from_ts,
            to_ts=to_ts,
        )

        events_by_type = self._events_by_type(match)

        top_search_queries = self._top_search_queries(match, limit=1)
        top_recommended_products = self._top_array_values(
            match=match,
            event_type="recommendation",
            array_field="recommended_product_ids",
            limit=1,
        )
        top_seller_products = self._top_scalar_values(
            match=match,
            event_type="seller_match",
            field="matched_product_id",
            limit=1,
        )
        top_seller_refs = self._top_array_values(
            match=match,
            event_type="seller_match",
            array_field="seller_refs",
            limit=1,
        )
        top_review_products = self._top_scalar_values(
            match=match,
            event_type="review",
            field="product_id",
            limit=1,
        )

        total_events = int(self.collection.count_documents(match))
        zero_result_search_count = self._zero_result_search_count(match)

        return {
            "status": "ok",
            "dashboard_db": self.db_name,
            "dashboard_collection": self.collection_name,
            "time_field": DASHBOARD_TS_FIELD,
            "filters": {
                "from_ts": from_ts,
                "to_ts": to_ts,
            },
            "kpis": {
                "total_events": total_events,
                "chat_count": int(events_by_type.get("chat", 0)),
                "search_count": int(events_by_type.get("search", 0)),
                "recommendation_count": int(events_by_type.get("recommendation", 0)),
                "review_count": int(events_by_type.get("review", 0)),
                "seller_match_count": int(events_by_type.get("seller_match", 0)),
                "error_count": int(events_by_type.get("error", 0)),
                "zero_result_search_count": zero_result_search_count,
                "unique_users": self._distinct_count("user_id", match),
                "unique_sessions": self._distinct_count("session_id", match),
            },
            "top": {
                "top_query": self._first_query_from_rows(top_search_queries),
                "top_recommended_product_id": self._first_id_from_rows(top_recommended_products),
                "top_seller_matched_product_id": self._first_id_from_rows(top_seller_products),
                "top_seller_ref": self._first_id_from_rows(top_seller_refs),
                "top_review_product_id": self._first_id_from_rows(top_review_products),
            },
            "event_range": {
                "first_event_ts": self._first_event_ts(match),
                "last_event_ts": self._last_event_ts(match),
            },
            "events_by_type": events_by_type,
        }

  
        

    def frontend_payload(
        self,
        from_ts: Optional[int] = None,
        to_ts: Optional[int] = None,
    ) -> Dict[str, Any]:
        data = self.kpis(from_ts=from_ts, to_ts=to_ts)

        if data.get("status") != "ok":
            return data

        kpis = data.get("kpis") or {}
        top = data.get("top") or {}
        event_range = data.get("event_range") or {}

        return {
            "status": "ok",
            "time_field": data.get("time_field", DASHBOARD_TS_FIELD),
            "filters": data.get("filters", {}),
            "cards": {
                "total_events": int(kpis.get("total_events", 0)),
                "chat_count": int(kpis.get("chat_count", 0)),
                "search_count": int(kpis.get("search_count", 0)),
                "recommendation_count": int(kpis.get("recommendation_count", 0)),
                "review_count": int(kpis.get("review_count", 0)),
                "seller_match_count": int(kpis.get("seller_match_count", 0)),
                "zero_result_search_count": int(kpis.get("zero_result_search_count", 0)),
                "unique_users": int(kpis.get("unique_users", 0)),
                "unique_sessions": int(kpis.get("unique_sessions", 0)),
            },
            "highlights": {
                "top_query": top.get("top_query"),
                "top_recommended_product_id": top.get("top_recommended_product_id"),
                "top_seller_matched_product_id": top.get("top_seller_matched_product_id"),
                "top_seller_ref": top.get("top_seller_ref"),
                "top_review_product_id": top.get("top_review_product_id"),
            },
            "event_range": {
                "first_event_ts": event_range.get("first_event_ts"),
                "last_event_ts": event_range.get("last_event_ts"),
            },
        }



    def frontend_payload(
        self,
        from_ts: Optional[int] = None,
        to_ts: Optional[int] = None,
    ) -> Dict[str, Any]:
        data = self.kpis(from_ts=from_ts, to_ts=to_ts)

        if data.get("status") != "ok":
            return {
                **data,
                "ui": {
                    "locale": "fa-IR",
                    "direction": "rtl",
                    "title": "داشبورد هوش مصنوعی",
                    "message": "داشبورد در حال حاضر در دسترس نیست.",
                },
            }

        kpis = data.get("kpis") or {}
        top = data.get("top") or {}
        event_range = data.get("event_range") or {}

        cards = {
            "total_events": int(kpis.get("total_events", 0)),
            "chat_count": int(kpis.get("chat_count", 0)),
            "search_count": int(kpis.get("search_count", 0)),
            "recommendation_count": int(kpis.get("recommendation_count", 0)),
            "review_count": int(kpis.get("review_count", 0)),
            "seller_match_count": int(kpis.get("seller_match_count", 0)),
            "error_count": int(kpis.get("error_count", 0)),
            "zero_result_search_count": int(kpis.get("zero_result_search_count", 0)),
            "unique_users": int(kpis.get("unique_users", 0)),
            "unique_sessions": int(kpis.get("unique_sessions", 0)),
        }

        highlights = {
            "top_query": self._safe_display_text(top.get("top_query")),
            "top_recommended_product_id": top.get("top_recommended_product_id"),
            "top_seller_matched_product_id": top.get("top_seller_matched_product_id"),
            "top_seller_ref": top.get("top_seller_ref"),
            "top_review_product_id": top.get("top_review_product_id"),
        }

        return {
            "status": "ok",
            "status_text": "موفق",
            "dashboard_db": data.get("dashboard_db"),
            "dashboard_collection": data.get("dashboard_collection"),
            "time_field": data.get("time_field", DASHBOARD_TS_FIELD),
            "filters": data.get("filters", {}),
            "cards": cards,
            "highlights": highlights,
            "event_range": {
                "first_event_ts": event_range.get("first_event_ts"),
                "last_event_ts": event_range.get("last_event_ts"),
            },
            "ui": {
                "locale": "fa-IR",
                "direction": "rtl",
                "title": "داشبورد هوش مصنوعی",
                "subtitle": "نمای کلی عملکرد AI Agent",
                "messages": {
                    "success": "اطلاعات داشبورد با موفقیت دریافت شد.",
                    "empty": "هنوز داده‌ای برای نمایش وجود ندارد.",
                    "seller_privacy_ok": "شناسه خام فروشنده نمایش داده نمی‌شود.",
                    "updated": "اطلاعات به‌روزرسانی شد.",
                },
                "sections": {
                    "cards": "کارت‌های آماری",
                    "highlights": "برترین‌ها",
                    "event_range": "بازه زمانی رویدادها",
                    "filters": "فیلترها",
                },
                "labels": {
                    "total_events": "کل رویدادها",
                    "chat_count": "تعداد گفتگوها",
                    "search_count": "تعداد جستجوها",
                    "recommendation_count": "تعداد پیشنهادها",
                    "review_count": "تحلیل نظرها",
                    "seller_match_count": "تطبیق فروشنده",
                    "error_count": "خطاها",
                    "zero_result_search_count": "جستجوهای بدون نتیجه",
                    "unique_users": "کاربران یکتا",
                    "unique_sessions": "نشست‌های یکتا",
                    "top_query": "پرتکرارترین جستجو",
                    "top_recommended_product_id": "محصول پیشنهادی برتر",
                    "top_seller_matched_product_id": "محصول برتر در تطبیق فروشنده",
                    "top_seller_ref": "کد امن فروشنده",
                    "top_review_product_id": "محصول برتر در تحلیل نظرها",
                    "first_event_ts": "اولین رویداد",
                    "last_event_ts": "آخرین رویداد",
                    "from_ts": "از زمان",
                    "to_ts": "تا زمان",
                },
            },
        }




    def _is_probably_mojibake_text(self, text: str) -> bool:
        if not text:
            return False

        markers = ("Ã", "Â", "Ù", "Ø", "Û", "Ð", "Ñ", "�")

        if any(marker in text for marker in markers):
            return True

        for ch in text:
            code = ord(ch)
            if 0x80 <= code <= 0x9F:
                return True

        return False

    def _repair_mojibake_text(self, text: str) -> str:
        s = str(text or "").strip()

        if not s:
            return ""

        if not self._is_probably_mojibake_text(s):
            return s

        candidates = [s]

        for source_encoding in ("latin1", "cp1252"):
            try:
                repaired = s.encode(source_encoding, errors="strict").decode(
                    "utf-8",
                    errors="strict",
                )
                candidates.append(repaired)
            except Exception:
                pass

        def score(value: str) -> int:
            markers = ("Ã", "Â", "Ù", "Ø", "Û", "Ð", "Ñ", "�")
            marker_count = sum(value.count(marker) for marker in markers)
            control_count = sum(
                1
                for ch in value
                if (0x80 <= ord(ch) <= 0x9F)
                or (ord(ch) < 32 and ch not in ("\n", "\r", "\t"))
            )
            return marker_count * 5 + control_count * 5 + value.count("�") * 10

        return min(candidates, key=score)

    def _safe_display_text(
        self,
        value: Any,
        max_len: int = 160,
    ) -> Optional[str]:
        if value is None:
            return None

        s = str(value).strip()

        if not s:
            return None

        s = self._repair_mojibake_text(s)

        s = "".join(
            ch
            for ch in s
            if ch in ("\n", "\r", "\t") or ord(ch) >= 32
        )

        s = s.replace("\r", " ").replace("\n", " ").replace("\t", " ")
        s = " ".join(s.split()).strip()

        if not s:
            return None

        if self._is_probably_mojibake_text(s):
            ascii_fallback = "".join(ch for ch in s if ord(ch) < 128).strip()
            ascii_fallback = " ".join(ascii_fallback.split()).strip()

            if len(ascii_fallback) >= 2:
                return ascii_fallback[:max_len]

            return None

        return s[:max_len]





    def component_logs(
        self,
        component: Optional[str] = None,
        user_id: Optional[str] = None,
        session_id: Optional[str] = None,
        from_ts: Optional[int] = None,
        to_ts: Optional[int] = None,
        limit: int = 50,
    ) -> Dict[str, Any]:
        if not self._is_ready():
            return {
                "status": "not_configured",
                "logs": [],
                "filters": {
                    "component": component,
                    "user_id": user_id,
                    "session_id": session_id,
                    "from_ts": from_ts,
                    "to_ts": to_ts,
                    "limit": limit,
                },
            }

        safe_limit = _safe_limit(limit, default=50, max_limit=200)

        match: Dict[str, Any] = {
            "type": "component_log",
        }

        if component and str(component).strip().lower() not in {"all", "*"}:
            match["component"] = str(component).strip().lower()

        if user_id:
            match["user_id"] = str(user_id).strip()

        if session_id:
            match["session_id"] = str(session_id).strip()

        ts_filter: Dict[str, Any] = {}

        if from_ts is not None:
            ts_filter["$gte"] = int(from_ts)

        if to_ts is not None:
            ts_filter["$lte"] = int(to_ts)

        if ts_filter:
            match[DASHBOARD_TS_FIELD] = ts_filter

        rows = list(
            self.collection.find(
                match,
                {
                    "_id": 0,
                    "created_at": 1,
                    "event_ts": 1,
                    "type": 1,
                    "feature": 1,
                    "component": 1,
                    "action": 1,
                    "status": 1,
                    "level": 1,
                    "message": 1,
                    "user_id": 1,
                    "guest_id": 1,
                    "session_id": 1,
                    "source": 1,
                    "meta": 1,
                },
            )
            .sort(DASHBOARD_TS_FIELD, -1)
            .limit(safe_limit)
        )

        return {
            "status": "ok",
            "time_field": DASHBOARD_TS_FIELD,
            "filters": {
                "component": component or "all",
                "user_id": user_id,
                "session_id": session_id,
                "from_ts": from_ts,
                "to_ts": to_ts,
                "limit": safe_limit,
            },
            "count": len(rows),
            "logs": rows,
        }







dashboard_reader = DashboardReader()