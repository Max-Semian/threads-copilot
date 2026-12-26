import httpx


def raise_for_status(resp: httpx.Response) -> None:
    # httpx's own message includes the request URL, and with it the access token.
    if not resp.is_success:
        raise httpx.HTTPStatusError(
            f"Meta API error {resp.status_code}: {resp.text[:200]}",
            request=resp.request,
            response=resp,
        )
