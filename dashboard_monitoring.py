



from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Any, Dict, List, Optional, Tuple

import requests

try:
    import redis
except Exception:  # pragma: no cover
    redis = None

try:
    from pymongo import MongoClient
except Exception:  # pragma: no cover
    MongoClient = None

try:
    from minio import Minio
except Exception:  # pragma: no cover
    Minio = None


def _now_ts() -> int:
    return int(time.time())


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        if value is None or value == "":
            return default
        return int(float(str(value).strip()))
    except Exception:
        return default


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(str(value).replace(",", "").strip())
    except Exception:
        return default


def _env(name: str, default: str = "") -> str:
    return str(os.getenv(name, default) or "").strip()


def _bool_env(name: str, default: bool = False) -> bool:
    value = _env(name, "1" if default else "0").lower()
    return value in {"1", "true", "yes", "on"}



def _revenue_currency() -> str:
    return _env("DASHBOARD_REVENUE_CURRENCY", "تومان") or "تومان"


def _revenue_multiplier() -> float:
    multiplier = _safe_float(_env("DASHBOARD_REVENUE_MULTIPLIER", "1"), 1.0)
    return multiplier if multiplier > 0 else 1.0


def _to_revenue_currency(value: Any) -> float:
    return round(_safe_float(value, 0.0) * _revenue_multiplier(), 4)




def _revenue_currency() -> str:
    return _env("DASHBOARD_REVENUE_CURRENCY", "تومان") or "تومان"


def _revenue_multiplier() -> float:
    multiplier = _safe_float(_env("DASHBOARD_REVENUE_MULTIPLIER", "1"), 1.0)
    return multiplier if multiplier > 0 else 1.0


def _to_revenue_currency(value: Any) -> float:
    return round(_safe_float(value, 0.0) * _revenue_multiplier(), 4)





def _safe_url(url: str) -> str:
    """
    Never expose tokens/secrets in dashboard output.
    """
    if not url:
        return ""

    clean = str(url)
    for key in ("api_key", "token", "secret", "password"):
        if key in clean.lower():
            clean = clean.replace(key, "***")
    return clean


def _backend_headers(
    key_env: str,
    header_env: str,
    fallback_key_env: str = "BACKEND_API_KEY",
    fallback_header_env: str = "BACKEND_API_KEY_HEADER",
) -> Dict[str, str]:
    headers = {
        "Accept": "application/json",
    }

    header_name = _env(header_env) or _env(fallback_header_env) or "x-api-key"
    api_key = _env(key_env) or _env(fallback_key_env)

    if header_name and api_key:
        headers[header_name] = api_key

    return headers


def _extract_list(payload: Any) -> List[Dict[str, Any]]:
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]

    if not isinstance(payload, dict):
        return []

    for key in ("data", "items", "rows", "results", "users", "products", "favorites"):
        value = payload.get(key)
        if isinstance(value, list):
            return [x for x in value if isinstance(x, dict)]

    data = payload.get("data")
    if isinstance(data, dict):
        for key in ("items", "rows", "results", "users", "products", "favorites", "data"):
            value = data.get(key)
            if isinstance(value, list):
                return [x for x in value if isinstance(x, dict)]

    return []


def _http_get_json(
    *,
    name: str,
    url: str,
    headers: Optional[Dict[str, str]] = None,
    timeout_s: float = 5.0,
    sample_mapper=None,
    return_rows: bool = False,
) -> Dict[str, Any]:
    started = time.time()

    if not url:
        return {
            "name": name,
            "ok": False,
            "status": "missing_url",
            "status_code": None,
            "latency_ms": None,
            "items_count": 0,
            "url": "",
            "error": "URL is not configured",
            "sample": [],
        }

    try:
        response = requests.get(
            url,
            headers=headers or {"Accept": "application/json"},
            timeout=timeout_s,
        )

        latency_ms = round((time.time() - started) * 1000, 2)
        status_code = response.status_code

        if status_code < 200 or status_code >= 300:
            return {
                "name": name,
                "ok": False,
                "status": "http_error",
                "status_code": status_code,
                "latency_ms": latency_ms,
                "items_count": 0,
                "url": _safe_url(url),
                "error": response.text[:300],
                "sample": [],
            }

        try:
            payload = response.json()
        except Exception:
            return {
                "name": name,
                "ok": False,
                "status": "invalid_json",
                "status_code": status_code,
                "latency_ms": latency_ms,
                "items_count": 0,
                "url": _safe_url(url),
                "error": "Response is not valid JSON",
                "sample": [],
            }

        rows = _extract_list(payload)

        sample_rows = rows[:3]
        if sample_mapper:
            safe_sample = []
            for row in sample_rows:
                try:
                    safe_sample.append(sample_mapper(row))
                except Exception:
                    safe_sample.append({})
            sample_rows = safe_sample

        result = {
            "name": name,
            "ok": True,
            "status": "ok",
            "status_code": status_code,
            "latency_ms": latency_ms,
            "items_count": len(rows),
            "url": _safe_url(url),
            "error": "",
            "sample": sample_rows,
        }

        # فقط برای محاسبه داخلی؛ قبل از خروجی نهایی pop می‌شود.
        if return_rows:
            result["_rows"] = rows

        return result

    except Exception as e:
        return {
            "name": name,
            "ok": False,
            "status": "exception",
            "status_code": None,
            "latency_ms": round((time.time() - started) * 1000, 2),
            "items_count": 0,
            "url": _safe_url(url),
            "error": str(e),
            "sample": [],
        }


def _seller_ref(raw_seller_id: Any) -> str:
    raw = str(raw_seller_id or "").strip()
    if not raw:
        return ""

    return hashlib.sha256(
        f"{raw}:digigo-dashboard-seller".encode("utf-8")
    ).hexdigest()[:16]


def _safe_seller_row(row: Dict[str, Any]) -> Dict[str, Any]:
    seller_id = row.get("id") or row.get("seller_id") or row.get("user_id")
    seller_name = (
        row.get("store_name")
        or row.get("shop_name")
        or row.get("seller_name")
        or row.get("full_name")
        or row.get("name")
        or "فروشنده DigiGo"
    )

    return {
        "seller_ref": _seller_ref(seller_id),
        "seller_name": str(seller_name or "فروشنده DigiGo"),
        "role": str(row.get("role") or "").lower(),
        "status": str(row.get("status") or "").upper(),
    }


def _is_active_seller(row: Dict[str, Any]) -> bool:
    role = str(row.get("role") or "").strip().lower()
    status = str(row.get("status") or "").strip().upper()
    return role == "seller" and status == "ACTIVE"


def _pick_product_id(row: Dict[str, Any]) -> str:
    product = row.get("product")
    if isinstance(product, dict):
        value = product.get("id") or product.get("product_id") or product.get("productId")
        if value is not None:
            return str(value)

    value = (
        row.get("id")
        or row.get("product_id")
        or row.get("productId")
        or row.get("code")
        or row.get("slug")
        or ""
    )

    return str(value or "")


def _pick_product_title(row: Dict[str, Any]) -> str:
    translation = row.get("translation")
    if isinstance(translation, dict):
        value = translation.get("name") or translation.get("title")
        if value:
            return str(value)

    return str(
        row.get("name")
        or row.get("title")
        or row.get("product_title")
        or row.get("slug")
        or "محصول"
    )


def _pick_product_price(row: Dict[str, Any]) -> Optional[float]:
    selected = row.get("selectedCurrencyPrice")
    if isinstance(selected, dict):
        value = selected.get("discountPrice") or selected.get("price")
        price = _safe_float(value, 0.0)
        return price if price > 0 else None

    prices = row.get("prices")
    if isinstance(prices, list):
        for item in prices:
            if not isinstance(item, dict):
                continue

            value = (
                item.get("discountPrice")
                or item.get("discount_price")
                or item.get("final_price")
                or item.get("price")
            )

            price = _safe_float(value, 0.0)
            if price > 0:
                return price

    value = (
        row.get("price")
        or row.get("final_price")
        or row.get("sale_price")
        or row.get("discountPrice")
        or row.get("discount_price")
    )

    price = _safe_float(value, 0.0)
    return price if price > 0 else None


def _infer_event_type(row: Dict[str, Any]) -> str:
    explicit = (
        row.get("event_type")
        or row.get("type")
        or row.get("action_type")
    )

    if explicit:
        value = str(explicit).strip().lower()

        if value in {"favorite", "cart", "purchased", "view"}:
            return "recommendation"

        return value

    source = str(row.get("source") or "").strip().lower()

    if "review" in source or "comments" in source:
        return "review"

    if "search" in source:
        return "search"

    if "chat" in source:
        return "chat"

    if "recommend" in source or "reco" in source:
        return "recommendation"

    if "seller" in source:
        return "seller_match"

    if "vision" in source:
        return "vision"

    return "unknown"


def _safe_product_row(row: Dict[str, Any]) -> Dict[str, Any]:
    brand = row.get("brand")
    if isinstance(brand, dict):
        brand_name = brand.get("name") or brand.get("slug") or brand.get("title")
    else:
        brand_name = row.get("brand_name") or row.get("brandName") or brand

    categories: List[str] = []

    raw_categories = row.get("categories")
    if isinstance(raw_categories, list):
        for item in raw_categories:
            if isinstance(item, dict):
                value = item.get("name") or item.get("slug") or item.get("title")
                if value:
                    categories.append(str(value))
            elif item:
                categories.append(str(item))

    category = row.get("category")
    if isinstance(category, dict):
        value = category.get("name") or category.get("slug") or category.get("title")
        if value:
            categories.append(str(value))
    elif category:
        categories.append(str(category))

    seller = row.get("seller")
    seller_raw_id = None
    seller_name = None

    if isinstance(seller, dict):
        seller_raw_id = seller.get("id") or seller.get("seller_id") or seller.get("user_id")
        seller_name = seller.get("fullName") or seller.get("full_name") or seller.get("name")

    price = _pick_product_price(row)

    currency = None
    prices = row.get("prices")
    if isinstance(prices, list) and prices:
        first_price = prices[0]
        if isinstance(first_price, dict):
            currency_obj = first_price.get("currency")
            if isinstance(currency_obj, dict):
                currency = currency_obj.get("code") or currency_obj.get("symbol")

    return {
        "product_id": _pick_product_id(row),
        "title": _pick_product_title(row),
        "slug": str(row.get("slug") or ""),
        "brand": str(brand_name or ""),
        "categories": list(dict.fromkeys(categories))[:5],
        "price": price,
        "currency": currency,
        "stock": _safe_int(row.get("stock"), 0),
        "seller_ref": _seller_ref(seller_raw_id),
        "seller_name": str(seller_name or "") if seller_name else "",
        "seller_label": str(row.get("sellerLabel") or row.get("sellerType") or ""),
        "rating_avg": _safe_float(row.get("ratingAvg"), 0.0),
        "rating_count": _safe_int(row.get("ratingCount"), 0),
        "image": str(row.get("coverUrl") or row.get("titleImage") or ""),
    }


def _safe_comment_row(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "comment_id": str(row.get("id") or row.get("comment_id") or ""),
        "product_id": str(row.get("product_id") or row.get("productId") or ""),
        "rating": _safe_float(row.get("rating") or row.get("score"), 0.0),
        "status": str(row.get("status") or ""),
        "created_at": str(row.get("createdAt") or row.get("created_at") or ""),
    }





def _pick_purchase_quantity(row: Dict[str, Any]) -> int:
    for key in (
        "quantity",
        "qty",
        "count",
        "product_count",
        "productCount",
        "order_qty",
        "orderQty",
    ):
        qty = _safe_int(row.get(key), 0)
        if qty > 0:
            return qty

    product = row.get("product")
    if isinstance(product, dict):
        for key in ("quantity", "qty", "count"):
            qty = _safe_int(product.get(key), 0)
            if qty > 0:
                return qty

    return 1


def _pick_purchase_revenue(row: Dict[str, Any]) -> float:
    # اگر backend مقدار نهایی سفارش/آیتم را داده باشد، همان را استفاده کن.
    for key in (
        "total",
        "total_price",
        "totalPrice",
        "paid_amount",
        "paidAmount",
        "final_amount",
        "finalAmount",
        "amount",
        "subtotal",
        "line_total",
        "lineTotal",
    ):
        amount = _safe_float(row.get(key), 0.0)
        if amount > 0:
            return amount

    qty = _pick_purchase_quantity(row)

    product = row.get("product")
    if isinstance(product, dict):
        unit_price = _pick_product_price(product)
        if unit_price:
            return round(unit_price * qty, 4)

    unit_price = _pick_product_price(row)
    if unit_price:
        return round(unit_price * qty, 4)

    return 0.0


def _safe_purchase_row(row: Dict[str, Any]) -> Dict[str, Any]:
    product = row.get("product") if isinstance(row.get("product"), dict) else row

    safe = _safe_product_row(product)
    qty = _pick_purchase_quantity(row)
    revenue = _pick_purchase_revenue(row)

    return {
        **safe,
        "quantity": qty,
        "revenue": revenue,
        "purchased_at": str(
            row.get("purchased_at")
            or row.get("purchasedAt")
            or row.get("created_at")
            or row.get("createdAt")
            or ""
        ),
        "order_id": str(
            row.get("order_id")
            or row.get("orderId")
            or row.get("purchase_id")
            or row.get("purchaseId")
            or ""
        ),
    }




class DashboardMonitoringReader:
    def __init__(self) -> None:
        self.default_sample_user_id = _env("DASHBOARD_SAMPLE_USER_ID", "7")
        self.default_sample_product_id = _env("DASHBOARD_SAMPLE_PRODUCT_ID", "31")

    # --------------------------
    # Mongo dashboard events
    # --------------------------
    def _mongo_client(self):
        if MongoClient is None:
            return None

        mongo_uri = _env("MONGO_URI")
        if not mongo_uri:
            return None

        mongo_timeout_ms = _safe_int(_env("DASHBOARD_MONGO_TIMEOUT_MS", "8000"), 8000)
        
        return MongoClient(
            mongo_uri,
            serverSelectionTimeoutMS=mongo_timeout_ms,
            connectTimeoutMS=mongo_timeout_ms,
            socketTimeoutMS=mongo_timeout_ms,
        )

    def _dashboard_collection(self):
        client = self._mongo_client()
        if client is None:
            return None, None

        db_name = (
            _env("DASHBOARD_MONGO_DB")
            or _env("MONGO_DASHBOARD_DB")
            or _env("MONGO_DB_DASHBOARD")
            or "atrass_ai_dashboard"
        )

        collection_name = (
            _env("DASHBOARD_MONGO_COLLECTION")
            or _env("MONGO_DASHBOARD_COLLECTION")
            or "dashboard_ai"
        )

        return client, client[db_name][collection_name]

    def _match_time(self, from_ts: Optional[int], to_ts: Optional[int]) -> Dict[str, Any]:
        match: Dict[str, Any] = {}

        time_filter: Dict[str, Any] = {}
        if from_ts is not None:
            time_filter["$gte"] = int(from_ts)
        if to_ts is not None:
            time_filter["$lte"] = int(to_ts)

        if time_filter:
            match["event_ts"] = time_filter

        return match

    def event_overview(
        self,
        from_ts: Optional[int] = None,
        to_ts: Optional[int] = None,
        limit: int = 20,
    ) -> Dict[str, Any]:
        client, collection = self._dashboard_collection()

        if collection is None:
            return {
                "ok": False,
                "status": "mongo_not_configured",
                "total_events": 0,
                "events_by_type": {},
                "latest_events": [],
                "error": "MongoDB dashboard collection is not available",
            }

        try:
            match = self._match_time(from_ts, to_ts)

            total_events = collection.count_documents(match)

            grouped = list(
                collection.aggregate([
                    {"$match": match},
                    {
                        "$group": {
                            "_id": {
                                "event_type": "$event_type",
                                "type": "$type",
                                "action_type": "$action_type",
                                "source": "$source",
                            },
                            "count": {"$sum": 1},
                        }
                    },
                    {"$sort": {"count": -1}},
                    ])
                )

            events_by_type: Dict[str, int] = {}

            for row in grouped:
                raw_id = row.get("_id") or {}
                if not isinstance(raw_id, dict):
                    raw_id = {"event_type": raw_id}

                event_kind = _infer_event_type(raw_id)
                events_by_type[event_kind] = events_by_type.get(event_kind, 0) + int(row.get("count") or 0)

            latest_events = list(
                collection.find(
                    match,
                    {
                        "_id": 0,
                        "event_type": 1,
                        "user_id": 1,
                        "session_id": 1,
                        "query": 1,
                        "product_id": 1,
                        "source": 1,
                        "status": 1,
                        "event_ts": 1,
                        "created_at": 1,
                        "metadata": 1,
                        "event_type": 1,
                        "type": 1,
                        "action_type": 1,
                    },
                )
                .sort("event_ts", -1)
                .limit(int(limit))
            )

            for row in latest_events:
                row["event_type"] = _infer_event_type(row)



            return {
                "ok": True,
                "status": "ok",
                "total_events": total_events,
                "events_by_type": events_by_type,
                "latest_events": latest_events,
                "error_count": events_by_type.get("error", 0),
                "chat_count": events_by_type.get("chat", 0),
                "search_count": events_by_type.get("search", 0),
                "recommendation_count": events_by_type.get("recommendation", 0),
                "seller_match_count": events_by_type.get("seller_match", 0),
                "review_count": events_by_type.get("review", 0),
                "vision_count": events_by_type.get("vision", 0),
            }

        except Exception as e:
            return {
                "ok": False,
                "status": "mongo_query_failed",
                "total_events": 0,
                "events_by_type": {},
                "latest_events": [],
                "error": str(e),
            }
        finally:
            try:
                client.close()
            except Exception:
                pass

    # --------------------------
    # Backend data sources
    # --------------------------
    def data_sources(
        self,
        sample_user_id: Optional[str] = None,
        sample_product_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        sample_user_id = str(sample_user_id or self.default_sample_user_id).strip()
        sample_product_id = str(sample_product_id or self.default_sample_product_id).strip()

        timeout_s = _safe_float(_env("DASHBOARD_BACKEND_TIMEOUT", "5"), 5.0)

        products_url = _env("BACKEND_PRODUCTS_URL")
        sellers_url = _env("BACKEND_SELLERS_AI_URL")
        seller_products_url_template = _env("BACKEND_SELLER_PRODUCTS_URL")
        favorites_url_template = _env("BACKEND_FAVORITES_URL")
        cart_url_template = _env("BACKEND_CART_URL")
        purchases_url_template = _env("BACKEND_PURCHASES_URL")
        comments_url_template = _env("BACKEND_COMMENTS_URL")

        products = _http_get_json(
        name="products_api",
        url=products_url,
        headers=_backend_headers(
            key_env="BACKEND_PRODUCTS_API_KEY",
            header_env="BACKEND_PRODUCTS_API_KEY_HEADER",),
        timeout_s=timeout_s,
        sample_mapper=_safe_product_row,
        )

        sellers = _http_get_json(
        name="sellers_api",
        url=sellers_url,
        headers=_backend_headers(
            key_env="BACKEND_SELLER_API_KEY",
            header_env="BACKEND_SELLER_API_KEY_HEADER",
        ),
        timeout_s=timeout_s,
        sample_mapper=_safe_seller_row,
        return_rows=True,
        )

        seller_rows = sellers.pop("_rows", [])
        active_sellers = [row for row in seller_rows if _is_active_seller(row)]

        
        

        seller_products_checks: List[Dict[str, Any]] = []

        for seller in active_sellers[:3]:
            seller_id = seller.get("id") or seller.get("seller_id") or seller.get("user_id")
            if not seller_id or not seller_products_url_template:
                continue

            url = seller_products_url_template.format(seller_id=seller_id)
            check = _http_get_json(
                name="seller_products_api",
                url=url,
                headers=_backend_headers(
                    key_env="BACKEND_SELLER_API_KEY",
                    header_env="BACKEND_SELLER_API_KEY_HEADER",
                ),
                timeout_s=timeout_s,
                sample_mapper=_safe_product_row,
            )

            check["seller"] = _safe_seller_row(seller)
            seller_products_checks.append(check)

        favorites = _http_get_json(
            name="favorites_api",
            url=favorites_url_template.format(user_id=sample_user_id, userId=sample_user_id)
            if favorites_url_template and sample_user_id
            else "",
            headers=_backend_headers(
                key_env="BACKEND_FAVORITES_API_KEY",
                header_env="BACKEND_FAVORITES_API_KEY_HEADER",
            ),
            timeout_s=timeout_s,
            sample_mapper=_safe_product_row,
        )

        cart = _http_get_json(
            name="cart_api",
            url=cart_url_template.format(user_id=sample_user_id, userId=sample_user_id)
            if cart_url_template and sample_user_id
            else "",
            headers=_backend_headers(
                key_env="BACKEND_CART_API_KEY",
                header_env="BACKEND_CART_API_KEY_HEADER",
            ),
            timeout_s=timeout_s,
            sample_mapper=_safe_product_row,
        )

        purchases = _http_get_json(
            name="purchased_api",
            url=purchases_url_template.format(user_id=sample_user_id, userId=sample_user_id)
            if purchases_url_template and sample_user_id
            else "",
            headers=_backend_headers(
                key_env="BACKEND_PURCHASES_API_KEY",
                header_env="BACKEND_PURCHASES_API_KEY_HEADER",
            ),
            timeout_s=timeout_s,
            sample_mapper=_safe_purchase_row,
            return_rows=True,
            )

        purchase_rows = purchases.pop("_rows", [])

        comments = _http_get_json(
            name="comments_api",
            url=comments_url_template.format(product_id=sample_product_id, productId=sample_product_id)
            if comments_url_template and sample_product_id
            else "",
            headers=_backend_headers(
                key_env="BACKEND_COMMENTS_API_KEY",
                header_env="BACKEND_COMMENTS_API_KEY_HEADER",
            ),
            timeout_s=timeout_s,
            sample_mapper=_safe_comment_row,
        )

        return {
            "sample_user_id": sample_user_id,
            "sample_product_id": sample_product_id,
            "products_api": products,
            "sellers_api": {
                **sellers,
                "active_sellers_count": len(active_sellers),
            },
            "seller_products_api": {
                "ok": any(x.get("ok") for x in seller_products_checks),
                "checked_sellers": len(seller_products_checks),
                "total_products_in_checked_sellers": sum(
                    int(x.get("items_count") or 0) for x in seller_products_checks
                ),
                "checks": seller_products_checks,
            },
            "favorites_api": favorites,
            "cart_api": cart,
            "purchased_api": purchases,
            "comments_api": comments,
            "_purchased_rows": purchase_rows,
            "purchase_attribution": {
                "ok": bool(purchases.get("ok")),
                "status": "connected" if purchases.get("ok") else "purchase_api_failed",
                "message": "Purchase API به داشبورد وصل است؛ درآمد AI بر اساس خریدهای sample user و سیگنال‌های AI محاسبه می‌شود.",
            },
        }

    # --------------------------
    # User personalization
    # --------------------------
    def user_personalization(
        self,
        sample_user_id: Optional[str] = None,
        from_ts: Optional[int] = None,
        to_ts: Optional[int] = None,
        limit: int = 10,
    ) -> Dict[str, Any]:
        sample_user_id = str(sample_user_id or self.default_sample_user_id).strip()
        overview = self.event_overview(from_ts=from_ts, to_ts=to_ts, limit=limit)
        sources = self.data_sources(sample_user_id=sample_user_id)

        favorite_count = int(sources["favorites_api"].get("items_count") or 0)
        cart_count = int(sources["cart_api"].get("items_count") or 0)
        purchased_count = int(sources["purchased_api"].get("items_count") or 0)

        events_by_type = overview.get("events_by_type") or {}
        chat_count = int(events_by_type.get("chat") or 0)
        search_count = int(events_by_type.get("search") or 0)
        seller_match_count = int(events_by_type.get("seller_match") or 0)
        recommendation_count = int(events_by_type.get("recommendation") or 0)

        # فوریت خرید اولیه؛ بعداً با purchase/order دقیق‌تر می‌شود.
        intent_score = 0
        intent_score += min(cart_count * 35, 70)
        intent_score += min(favorite_count * 8, 32)
        intent_score += min(purchased_count * 10, 30)
        intent_score += min(seller_match_count * 5, 30)
        intent_score += min(search_count * 2, 20)
        intent_score += min(chat_count * 2, 20)
        intent_score += min(recommendation_count * 2, 20)
        intent_score = min(intent_score, 100)

        if intent_score >= 75:
            intent_label = "high"
            intent_text = "فوریت خرید بالا"
        elif intent_score >= 40:
            intent_label = "medium"
            intent_text = "فوریت خرید متوسط"
        else:
            intent_label = "low"
            intent_text = "فوریت خرید پایین"

        return {
            "sample_user_id": sample_user_id,
            "intent": {
                "score": intent_score,
                "label": intent_label,
                "text": intent_text,
            },
            "signals": {
                "favorite_count": favorite_count,
                "cart_count": cart_count,
                "purchased_count": purchased_count,
                "chat_count": chat_count,
                "search_count": search_count,
                "recommendation_count": recommendation_count,
                "seller_match_count": seller_match_count,
            },
            "favorite_products_sample": sources["favorites_api"].get("sample") or [],
            "cart_products_sample": sources["cart_api"].get("sample") or [],
            "purchased_products_sample": sources["purchased_api"].get("sample") or [],
        }

    # --------------------------
    # Seller monitoring
    # --------------------------
    def seller_monitoring(self) -> Dict[str, Any]:
        sources = self.data_sources()

        sellers_info = sources.get("sellers_api", {}) or {}
        active_sellers_count = int(sellers_info.get("active_sellers_count") or 0)

        seller_checks = sources.get("seller_products_api", {}).get("checks") or []
        active_sellers = [
            check.get("seller")
            for check in seller_checks
            if isinstance(check.get("seller"), dict)
        ]

        seller_product_cards: List[Dict[str, Any]] = []

        for check in sources.get("seller_products_api", {}).get("checks") or []:
            seller = check.get("seller") or {}

            for product in check.get("sample") or []:
                seller_product_cards.append({
                    "seller_ref": seller.get("seller_ref"),
                    "seller_name": seller.get("seller_name"),
                    "product_id": _pick_product_id(product),
                    "product_title": _pick_product_title(product),
                    "price": _pick_product_price(product),
                    "ai_matched_count": 0,
                    "ai_orders_count": 0,
                    "ai_revenue": 0,
                    "revenue_status": "waiting_for_purchase_endpoint",
                })

        return {
            "active_sellers_count": active_sellers_count,
            "sellers_sample": active_sellers,
            "seller_products_sample": seller_product_cards,
            "revenue_status": {
                "ok": False,
                "message": "درآمد فروشنده از AI بعداً با purchase endpoint محاسبه می‌شود.",
            },
        }

    # --------------------------
    # System status
    # --------------------------
    def mongo_status(self) -> Dict[str, Any]:
        if MongoClient is None:
            return {
                "ok": False,
                "status": "library_missing",
                "message": "pymongo is not installed",
            }

        mongo_uri = _env("MONGO_URI")
        if not mongo_uri:
            return {
                "ok": False,
                "status": "not_configured",
                "message": "MONGO_URI is not configured",
            }

        try:
            client = self._mongo_client()
            client.admin.command("ping")
            client.close()

            return {
                "ok": True,
                "status": "ok",
                "message": "MongoDB ping ok",
            }
        except Exception as e:
            return {
                "ok": False,
                "status": "failed",
                "message": str(e),
            }

    def redis_status(self) -> Dict[str, Any]:
        if redis is None:
            return {
                "ok": False,
                "status": "library_missing",
                "message": "redis library is not installed",
            }

        try:
            redis_url = _env("REDIS_URL")

            if redis_url:
                client = redis.from_url(
                    redis_url,
                    socket_connect_timeout=2,
                    socket_timeout=2,
                    decode_responses=True,
                )
            else:
                host = _env("REDIS_HOST", "localhost")
                port = _safe_int(_env("REDIS_PORT", "6379"), 6379)
                db = _safe_int(_env("REDIS_DB", "0"), 0)
                password = _env("REDIS_PASSWORD") or None

                client = redis.Redis(
                    host=host,
                    port=port,
                    db=db,
                    password=password,
                    socket_connect_timeout=2,
                    socket_timeout=2,
                    decode_responses=True,
                )

            client.ping()

            return {
                "ok": True,
                "status": "ok",
                "message": "Redis ping ok",
            }

        except Exception as e:
            return {
                "ok": False,
                "status": "failed",
                "message": str(e),
            }

    def _open_redis_client(self):
        """Ad-hoc Redis connection, same construction as redis_status() —
        this module has no import path to server_worker.py's in-process
        store singletons, so features backed by Redis are checked by
        reading their known keys directly instead."""
        if redis is None:
            return None

        redis_url = _env("REDIS_URL")

        if redis_url:
            return redis.from_url(
                redis_url,
                socket_connect_timeout=2,
                socket_timeout=2,
                decode_responses=True,
            )

        return redis.Redis(
            host=_env("REDIS_HOST", "localhost"),
            port=_safe_int(_env("REDIS_PORT", "6379"), 6379),
            db=_safe_int(_env("REDIS_DB", "0"), 0),
            password=_env("REDIS_PASSWORD") or None,
            socket_connect_timeout=2,
            socket_timeout=2,
            decode_responses=True,
        )

    def live_pricing_status(self) -> Dict[str, Any]:
        if redis is None:
            return {
                "ok": False,
                "status": "library_missing",
                "message": "redis library is not installed",
            }

        prefix = _env("LIVE_PRICING_REDIS_PREFIX", "digigo:live_pricing:")

        try:
            client = self._open_redis_client()
            raw = client.get(f"{prefix}usd_toman_rate")

            if not raw:
                return {
                    "ok": False,
                    "status": "no_rate_yet",
                    "rate": None,
                    "source": None,
                    "updated_at": None,
                    "message": "No USD/Toman rate cached yet.",
                }

            doc = json.loads(raw)
            rate = _safe_float(doc.get("rate"), 0.0)

            return {
                "ok": rate > 0,
                "status": "ok" if rate > 0 else "invalid_cached_rate",
                "rate": rate if rate > 0 else None,
                "source": doc.get("source"),
                "updated_at": doc.get("updated_at"),
                "message": f"Live rate cached (source={doc.get('source')})" if rate > 0 else "Cached rate is invalid.",
            }

        except Exception as e:
            return {
                "ok": False,
                "status": "failed",
                "rate": None,
                "source": None,
                "updated_at": None,
                "message": str(e),
            }

    def spec_explainer_status(self) -> Dict[str, Any]:
        api_key = _env("OPENAI_API_KEY").strip()
        normalized = api_key.lower()

        invalid_keys = {
            "", "openai_api_key", "your_openai_api_key", "your-real-key-here",
            "none", "null", "undefined", "...", "sk-...",
        }

        if normalized in invalid_keys or "your" in normalized or "placeholder" in normalized:
            return {
                "ok": False,
                "status": "needs_openai_key",
                "message": "OPENAI_API_KEY is empty or a placeholder; Spec Explainer produces no output yet.",
            }

        return {
            "ok": True,
            "status": "ready",
            "message": "OPENAI_API_KEY looks configured.",
        }

    def product_memory_status(self) -> Dict[str, Any]:
        if redis is None:
            return {
                "ok": False,
                "status": "library_missing",
                "message": "redis library is not installed",
            }

        prefix = _env("PRODUCT_MEMORY_REDIS_PREFIX", "digigo:product_memory:")

        try:
            client = self._open_redis_client()
            client.ping()

            sampled_keys = []
            for key in client.scan_iter(match=f"{prefix}consent:*", count=100):
                sampled_keys.append(key)
                if len(sampled_keys) >= 100:
                    break

            count = len(sampled_keys)

            return {
                "ok": True,
                "status": "active" if count > 0 else "no_usage_yet",
                "consent_keys_sampled": count,
                "message": f"~{count} consent record(s) found (sampled)" if count > 0 else "Redis reachable, no consent records yet.",
            }

        except Exception as e:
            return {
                "ok": False,
                "status": "failed",
                "consent_keys_sampled": 0,
                "message": str(e),
            }

    def minio_status(self) -> Dict[str, Any]:
        endpoint = _env("MINIO_ENDPOINT")
        access_key = _env("MINIO_ACCESS_KEY")
        secret_key = _env("MINIO_SECRET_KEY")
        bucket = _env("MINIO_BUCKET_NAME", "products")
        secure = _bool_env("MINIO_SECURE", True)

        if Minio is None:
            return {
                "ok": False,
                "status": "library_missing",
                "message": "minio library is not installed",
            }

        if (
            not endpoint
            or not access_key
            or not secret_key
            or access_key in {".", "...", "YOUR_ACCESS_KEY"}
            or secret_key in {".", "...", "YOUR_SECRET_KEY"}
        ):
            return {
                "ok": False,
                "status": "not_configured",
                "endpoint": endpoint,
                "bucket": bucket,
                "message": "MinIO credentials are not configured",
            }

        try:
            client = Minio(
                endpoint=endpoint,
                access_key=access_key,
                secret_key=secret_key,
                secure=secure,
            )

            exists = client.bucket_exists(bucket)

            return {
                "ok": bool(exists),
                "status": "ok" if exists else "bucket_missing",
                "endpoint": endpoint,
                "bucket": bucket,
                "message": "MinIO bucket exists" if exists else "MinIO bucket does not exist",
            }

        except Exception as e:
            return {
                "ok": False,
                "status": "failed",
                "endpoint": endpoint,
                "bucket": bucket,
                "message": str(e),
            }

    def system_status(self) -> Dict[str, Any]:
        mongo = self.mongo_status()
        redis_status = self.redis_status()
        minio = self.minio_status()

        all_ok = bool(mongo.get("ok")) and bool(redis_status.get("ok"))

        if minio.get("status") == "not_configured":
            overall = "degraded"
        elif all_ok and minio.get("ok"):
            overall = "ok"
        else:
            overall = "degraded"

        return {
            "overall": overall,
            "mongo": mongo,
            "redis": redis_status,
            "minio": minio,
        }

    # --------------------------
    # Token usage
    # --------------------------
    def token_usage(
        self,
        from_ts: Optional[int] = None,
        to_ts: Optional[int] = None,
    ) -> Dict[str, Any]:
        client = self._mongo_client()

        monthly_token_budget = _safe_int(_env("AI_TOKEN_MONTHLY_BUDGET", "0"), 0)
        monthly_cost_budget = _safe_float(_env("AI_COST_MONTHLY_BUDGET_USD", "0"), 0.0)

        if client is None:
            return {
                "ok": False,
                "status": "not_configured",
                "message": "Token usage collection is not configured yet",
                "used_tokens": 0,
                "remaining_tokens": monthly_token_budget,
                "used_cost": 0,
                "remaining_cost": monthly_cost_budget,
                "by_feature": [],
            }

        try:
            db_name = _env("MONGO_DB", "attras_ai")
            collection_name = _env("AI_TOKEN_USAGE_COLLECTION", "ai_token_usage")
            collection = client[db_name][collection_name]

            match = self._match_time(from_ts, to_ts)

            rows = list(
                collection.aggregate([
                    {"$match": match},
                    {
                        "$group": {
                            "_id": "$feature",
                            "total_tokens": {"$sum": "$total_tokens"},
                            "prompt_tokens": {"$sum": "$prompt_tokens"},
                            "completion_tokens": {"$sum": "$completion_tokens"},
                            "estimated_cost": {"$sum": "$estimated_cost"},
                            "calls": {"$sum": 1},
                        }
                    },
                    {"$sort": {"total_tokens": -1}},
                ])
            )

            used_tokens = sum(_safe_int(row.get("total_tokens"), 0) for row in rows)
            used_cost = sum(_safe_float(row.get("estimated_cost"), 0.0) for row in rows)

            return {
                "ok": True,
                "status": "ok",
                "used_tokens": used_tokens,
                "remaining_tokens": max(monthly_token_budget - used_tokens, 0)
                if monthly_token_budget > 0
                else None,
                "used_cost": round(used_cost, 6),
                "remaining_cost": round(max(monthly_cost_budget - used_cost, 0), 6)
                if monthly_cost_budget > 0
                else None,
                "monthly_token_budget": monthly_token_budget or None,
                "monthly_cost_budget": monthly_cost_budget or None,
                "by_feature": [
                    {
                        "feature": str(row.get("_id") or "unknown"),
                        "calls": _safe_int(row.get("calls"), 0),
                        "prompt_tokens": _safe_int(row.get("prompt_tokens"), 0),
                        "completion_tokens": _safe_int(row.get("completion_tokens"), 0),
                        "total_tokens": _safe_int(row.get("total_tokens"), 0),
                        "estimated_cost": round(_safe_float(row.get("estimated_cost"), 0.0), 6),
                    }
                    for row in rows
                ],
            }

        except Exception as e:
            return {
                "ok": False,
                "status": "failed",
                "message": str(e),
                "used_tokens": 0,
                "remaining_tokens": monthly_token_budget,
                "used_cost": 0,
                "remaining_cost": monthly_cost_budget,
                "by_feature": [],
            }
        finally:
            try:
                client.close()
            except Exception:
                pass

    # --------------------------
    # Business / Revenue
    # --------------------------
    def business_revenue_placeholder(self) -> Dict[str, Any]:
        return {
            "ok": False,
            "status": "waiting_for_purchase_endpoint",
            "ai_revenue": 0,
            "ai_orders_count": 0,
            "currency": _revenue_currency(),
            "channels": {
                "chatbot": {"orders": 0, "revenue": 0},
                "search": {"orders": 0, "revenue": 0},
                "recommendation": {"orders": 0, "revenue": 0},
                "vision": {"orders": 0, "revenue": 0},
                "seller_match": {"orders": 0, "revenue": 0},
            },
            "message": "خرید موفق بعداً با endpoint خرید backend وصل می‌شود؛ فعلاً درآمد واقعی قابل محاسبه نیست.",
        }


    def _user_ai_channel_counts(
        self,
        sample_user_id: str,
        from_ts: Optional[int] = None,
        to_ts: Optional[int] = None,
    ) -> Dict[str, int]:
        counts = {
            "chatbot": 0,
            "search": 0,
            "recommendation": 0,
            "vision": 0,
            "seller_match": 0,
        }

        client, collection = self._dashboard_collection()
        if collection is None:
            return counts

        try:
            match = self._match_time(from_ts, to_ts)

            user_values: List[Any] = [str(sample_user_id)]
            user_int = _safe_int(sample_user_id, -1)
            if user_int >= 0:
                user_values.append(user_int)

            match["user_id"] = {"$in": user_values}

            rows = list(
                collection.aggregate([
                    {"$match": match},
                    {
                        "$group": {
                            "_id": {
                                "event_type": "$event_type",
                                "type": "$type",
                                "action_type": "$action_type",
                                "source": "$source",
                            },
                            "count": {"$sum": 1},
                        }
                    },
                ])
            )

            for row in rows:
                raw_id = row.get("_id") or {}
                if not isinstance(raw_id, dict):
                    raw_id = {"type": raw_id}

                event_type = _infer_event_type(raw_id)
                count = _safe_int(row.get("count"), 0)

                if event_type == "chat":
                    counts["chatbot"] += count
                elif event_type == "search":
                    counts["search"] += count
                elif event_type == "recommendation":
                    counts["recommendation"] += count
                elif event_type == "vision":
                    counts["vision"] += count
                elif event_type == "seller_match":
                    counts["seller_match"] += count

            return counts

        except Exception:
            return counts

        finally:
            try:
                client.close()
            except Exception:
                pass


    def business_revenue_from_purchases(
        self,
        sources: Dict[str, Any],
        sample_user_id: Optional[str] = None,
        from_ts: Optional[int] = None,
        to_ts: Optional[int] = None,
    ) -> Dict[str, Any]:
        sample_user_id = str(sample_user_id or self.default_sample_user_id).strip()

        purchases_api = sources.get("purchased_api") or {}
        purchase_rows = sources.get("_purchased_rows") or []

        currency = _revenue_currency()

        channels = {
            "chatbot": {"orders": 0, "revenue": 0},
            "search": {"orders": 0, "revenue": 0},
            "recommendation": {"orders": 0, "revenue": 0},
            "vision": {"orders": 0, "revenue": 0},
            "seller_match": {"orders": 0, "revenue": 0},
        }

        gross_orders_count = len(purchase_rows)
        gross_revenue_source = round(
            sum(_pick_purchase_revenue(row) for row in purchase_rows if isinstance(row, dict)),
            4,
        )

        gross_revenue = _to_revenue_currency(gross_revenue_source)

        ai_channel_counts = self._user_ai_channel_counts(
            sample_user_id=sample_user_id,
            from_ts=from_ts,
            to_ts=to_ts,
        )

       
        primary_channel = None
        for channel in ("seller_match", "recommendation", "chatbot", "search", "vision"):
            if int(ai_channel_counts.get(channel) or 0) > 0:
                primary_channel = channel
                break

        ai_orders_count = 0
        ai_revenue = 0.0

        if gross_orders_count > 0 and gross_revenue > 0 and primary_channel:
            ai_orders_count = gross_orders_count
            ai_revenue = gross_revenue
            channels[primary_channel] = {
                "orders": ai_orders_count,
                "revenue": round(ai_revenue, 4),
            }

        if not purchases_api.get("ok"):
            status = "purchase_api_failed"
            ok = False
            message = "Purchase API خطا دارد؛ درآمد AI قابل محاسبه نیست."
        elif gross_orders_count <= 0:
            status = "no_purchases"
            ok = True
            message = "Purchase API وصل است، اما برای sample user خریدی پیدا نشد."
        elif not primary_channel:
            status = "no_ai_attribution"
            ok = True
            message = "خرید پیدا شد، اما برای این کاربر سیگنال AI جهت attribution پیدا نشد."
        else:
            status = "ok"
            ok = True
            message = f"درآمد AI بر اساس purchase API و سیگنال‌های AI کاربر sample محاسبه شد. کانال اصلی: {primary_channel}"

        return {
            "ok": ok,
            "status": status,
            "ai_revenue": round(ai_revenue, 4),
            "ai_orders_count": ai_orders_count,
            "gross_purchase_revenue": round(gross_revenue, 4),
            "gross_purchase_revenue_source": gross_revenue_source,
            "revenue_multiplier": _revenue_multiplier(),
            "gross_purchase_orders_count": gross_orders_count,
            "currency": currency,
            "channels": channels,
            "sample_user_id": sample_user_id,
            "ai_event_counts": ai_channel_counts,
            "primary_attribution_channel": primary_channel,
            "attribution_mode": "sample_user_inferred_from_dashboard_events",
            "message": message,
        }
    # --------------------------
    # Feature checks
    # --------------------------
    def feature_checks(self, overview: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        overview = overview or self.event_overview(limit=10)
        events_by_type = overview.get("events_by_type") or {}
        system = self.system_status()
        sources = self.data_sources()

        def event_check(name: str, event_type: str, label: str) -> Dict[str, Any]:
            count = int(events_by_type.get(event_type) or 0)
            return {
                "name": name,
                "label": label,
                "ok": count > 0,
                "status": "active" if count > 0 else "no_events_yet",
                "count": count,
            }

        return {
            "dashboard_analytics": {
                "ok": bool(overview.get("ok")),
                "status": overview.get("status"),
                "message": "Dashboard Mongo analytics is readable"
                if overview.get("ok")
                else overview.get("error", "Dashboard analytics unavailable"),
            },
            "smart_search": event_check("smart_search", "search", "Smart Search"),
            "recommendations": event_check("recommendations", "recommendation", "Recommendations"),
            "chatbot": event_check("chatbot", "chat", "Chatbot"),
            "seller_matching": event_check("seller_matching", "seller_match", "Seller Matching"),
            "review_analyzer": event_check("review_analyzer", "review", "Review Analyzer"),
            "vision": {
                "name": "vision",
                "label": "Vision Search",
                "ok": system["minio"].get("ok") or int(events_by_type.get("vision") or 0) > 0,
                "status": system["minio"].get("status"),
                "count": int(events_by_type.get("vision") or 0),
                "message": system["minio"].get("message"),
            },
            "redis": system["redis"],
            "mongo": system["mongo"],
            "minio": system["minio"],
            "backend_products": sources["products_api"],
            "backend_sellers": sources["sellers_api"],
            "backend_seller_products": sources["seller_products_api"],
            "backend_favorites": sources["favorites_api"],
            "backend_cart": sources["cart_api"],
            "backend_purchased": sources["purchased_api"],
            "backend_comments": sources["comments_api"],
            "buying_mission": event_check("buying_mission", "buying_mission", "AI Buying Mission"),
            "upgrade_advisor": event_check("upgrade_advisor", "upgrade_advisor", "AI Upgrade Advisor"),
            "product_memory": {**self.product_memory_status(), "name": "product_memory", "label": "AI Product Memory"},
            "spec_explainer": {**self.spec_explainer_status(), "name": "spec_explainer", "label": "AI Spec Explainer"},
            "live_pricing": {**self.live_pricing_status(), "name": "live_pricing", "label": "Live Pricing"},
        }

    # --------------------------
    # Final payload for React dashboard
    # --------------------------
    def monitoring_payload(
        self,
        from_ts: Optional[int] = None,
        to_ts: Optional[int] = None,
        sample_user_id: Optional[str] = None,
        sample_product_id: Optional[str] = None,
        limit: int = 20,
    ) -> Dict[str, Any]:
        overview = self.event_overview(from_ts=from_ts, to_ts=to_ts, limit=limit)
        sources = self.data_sources(
            sample_user_id=sample_user_id,
            sample_product_id=sample_product_id,
        )

        system = self.system_status()
        business = self.business_revenue_from_purchases(
            sources=sources,
            sample_user_id=sample_user_id or self.default_sample_user_id,
            from_ts=from_ts,
            to_ts=to_ts,
        )


        public_sources = {
            key: value
            for key, value in sources.items()
            if not str(key).startswith("_")
        }



        users = self.user_personalization(
            sample_user_id=sample_user_id,
            from_ts=from_ts,
            to_ts=to_ts,
            limit=limit,
        )
        sellers = self.seller_monitoring()
        tokens = self.token_usage(from_ts=from_ts, to_ts=to_ts)
        features = self.feature_checks(overview=overview)

        return {
            "status": "ok",
            "generated_at": _now_ts(),
            "filters": {
                "from_ts": from_ts,
                "to_ts": to_ts,
                "sample_user_id": sample_user_id or self.default_sample_user_id,
                "sample_product_id": sample_product_id or self.default_sample_product_id,
                "limit": limit,
            },
            "overview": overview,
            "business": business,
            "users": users,
            "sellers": sellers,
            "data_sources": public_sources,
            "system": system,
            "tokens": tokens,
            "features": features,
            "logs": {
                "latest_events": overview.get("latest_events") or [],
                "error_count": overview.get("error_count") or 0,
            },
            "notes": {
                "purchase_endpoint": "Purchase API به بخش AI Revenue وصل شده است؛ attribution فعلاً بر اساس sample user و رویدادهای AI همان کاربر انجام می‌شود.",
                "seller_id_privacy": "در خروجی dashboard از seller_ref استفاده شده و seller_id خام نمایش داده نمی‌شود.",
                "token_usage": "برای لاگ دقیق token باید هنگام call مدل، event مصرف توکن ذخیره شود.",
            },
        }


dashboard_monitoring_reader = DashboardMonitoringReader()


