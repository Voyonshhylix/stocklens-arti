"""ARTi Enterprise API 客户端。

重要：官方文档页面为 JavaScript 渲染，当前环境无法取得正文。
因此这里不猜测任何接口地址、认证头或请求体格式：
只有在 .env 中显式提供 ARTI_BASE_URL / ARTI_ENDPOINTS_JSON / ARTI_AUTH_HEADER / ARTI_API_KEY
且 STOCKLENS_MODE=live 时才会发起真实请求，否则一律走 Mock 并如实标注。
"""

from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from typing import Any

import httpx

from ..app.budget import BudgetExhausted
from ..app.config import Settings, settings
from .transport import LiveDisabled, live_allowed, request_json

logger = logging.getLogger("stocklens.arti")


class ArtiError(RuntimeError):
    pass


class ArtiNotConfigured(ArtiError):
    pass


class ArtiRequestError(ArtiError):
    pass


def _describe_key(key: str) -> str:
    """日志中只描述长度，绝不输出密钥内容。"""
    return f"<redacted:{len(key)} chars>" if key else "<empty>"


class BaseArtiClient(ABC):
    @property
    @abstractmethod
    def mode(self) -> str:
        ...

    @abstractmethod
    async def fetch(self, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        ...


class ArtiClient(BaseArtiClient):
    """按显式配置调用 ARTi；未配置时拒绝请求而不是伪造响应。"""

    def __init__(self, config: Settings | None = None, *, session: str = "market"):
        self.config = config or settings
        self.session = session

    @property
    def mode(self) -> str:
        if self._is_configured():
            return "live"
        return "mock"

    def _is_configured(self) -> bool:
        return self.config.is_live and self.config.arti_configured and live_allowed()

    def _headers(self) -> dict[str, str]:
        scheme = self.config.arti_auth_scheme.strip()
        if scheme and scheme.lower() != "raw":
            value = f"{scheme} {self.config.arti_api_key}"
        else:
            value = self.config.arti_api_key
        return {
            self.config.arti_auth_header: value,
            "Accept": "application/json",
        }

    def _url(self, endpoint: str) -> str:
        path = self.config.arti_endpoints.get(endpoint, "").strip()
        if not path:
            raise ArtiNotConfigured(
                f"ARTI_ENDPOINTS_JSON 中未配置逻辑端点 '{endpoint}'，已跳过真实请求"
            )
        if path.startswith("http://") or path.startswith("https://"):
            return path
        return f"{self.config.arti_base_url}/{path.lstrip('/')}"

    async def fetch(self, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        if not self._is_configured():
            raise ArtiNotConfigured(
                "ARTi 未完整配置（需要 STOCKLENS_MODE=live、API Key、Base URL、认证 Header 与端点映射）"
            )

        url = self._url(endpoint)
        headers = self._headers()
        logger.info(
            "ARTi 请求准备完成 endpoint=%s key=%s timeout=%s",
            endpoint,
            _describe_key(self.config.arti_api_key),
            self.config.arti_timeout,
        )

        last_error: Exception | None = None
        for attempt in range(self.config.arti_max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=self.config.arti_timeout) as client:
                    payload = await request_json(
                        client, "GET", url, session=self.session, channel=f"market:{endpoint}",
                        retry=attempt > 0, params=params, headers=headers,
                    )
                logger.info("ARTi 请求成功 endpoint=%s attempt=%s", endpoint, attempt + 1)
                return payload

            except (BudgetExhausted, LiveDisabled) as exc:
                raise ArtiRequestError(str(exc)) from None
            except (httpx.HTTPError, ValueError, ArtiRequestError) as exc:
                last_error = exc
                logger.warning(
                    "ARTi 请求失败 endpoint=%s attempt=%s error=%s",
                    endpoint,
                    attempt + 1,
                    type(exc).__name__,
                )
                if attempt < self.config.arti_max_retries:
                    await asyncio.sleep(0.4 * (2**attempt))

        raise ArtiRequestError(
            f"ARTi 请求在 {self.config.arti_max_retries + 1} 次尝试后失败: "
            f"{type(last_error).__name__ if last_error else 'unknown'}"
        )


class MockArtiClient(BaseArtiClient):
    """与真实客户端同接口的离线数据源。"""

    mode = "mock"

    async def fetch(self, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        symbol = str(params.get("symbol", "")).upper()
        as_of = str(params.get("as_of", ""))
        return {
            "mode": "mock",
            "endpoint": endpoint,
            "symbol": symbol,
            "as_of": as_of,
            "data": {
                "note": "演示用示例数据，非实时行情或官方财报",
                "snapshot": f"{symbol} 的示例 {endpoint} 快照",
            },
        }


async def fetch_market_data(
    client: BaseArtiClient, symbol: str, as_of: str
) -> tuple[dict[str, Any], str]:
    """返回 (数据, 实际数据模式)。真实端点失败时自动回退 Mock 并标注。"""
    if client.mode == "mock":
        return {}, "mock"

    data: dict[str, Any] = {}
    failures: list[str] = []
    for endpoint in ("quote", "financials"):
        try:
            data[endpoint] = await client.fetch(
                endpoint, {"symbol": symbol, "as_of": as_of}
            )
        except ArtiError as exc:
            failures.append(f"{endpoint}: {exc}")

    if failures:
        logger.warning("ARTi 回退 Mock，原因=%s", "; ".join(failures))
        mock = MockArtiClient()
        for endpoint in ("quote", "financials"):
            data[endpoint] = await mock.fetch(
                endpoint, {"symbol": symbol, "as_of": as_of}
            )
        return data, "mock_fallback"

    return data, "live"


def get_arti_client(session: str) -> BaseArtiClient:
    return ArtiClient(session=session)
