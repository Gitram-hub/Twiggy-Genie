import argparse
import asyncio
import json

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

MANDATORY = {
    "search_restaurants", "get_menu", "add_to_cart", "view_cart",
    "preview_order", "place_order", "track_order", "cancel_order",
}


async def main(base_url):
    async with httpx.AsyncClient(base_url=base_url) as client:
        async def create_user(budget=500):
            response = await client.post(
                "/api/eval/token",
                json={"diet": "veg", "allergens": ["peanuts"], "city": "Bangalore", "budget": budget},
            )
            response.raise_for_status()
            return {"Authorization": f"Bearer {response.json()['token']}"}

        owner, outsider = await create_user(), await create_user()
        high_value_user = await create_user(budget=None)
    mcp_url = base_url.rstrip("/") + "/mcp"
    async with (
        streamablehttp_client(mcp_url, headers=owner) as (r1, w1, _),
        streamablehttp_client(mcp_url, headers=outsider) as (r2, w2, _),
        ClientSession(r1, w1) as first,
        ClientSession(r2, w2) as second,
    ):
        await first.initialize()
        await second.initialize()
        names = {tool.name for tool in (await first.list_tools()).tools}
        assert MANDATORY <= names

        async def call(session, name, **arguments):
            result = await session.call_tool(name, arguments)
            assert not result.isError, result
            return json.loads(result.content[0].text)

        async def success(session, name, **arguments):
            result = await call(session, name, **arguments)
            assert result["ok"], result
            return result["data"]

        async def reject(session, name, code, **arguments):
            result = await call(session, name, **arguments)
            assert result["ok"] is False and result["error"]["code"] == code, result

        await reject(first, "place_order", "CONFIRMATION_INVALID", confirmation_id="unknown")
        search = await success(first, "search_restaurants", city="Bangalore", limit=10)
        dishes = [dish for restaurant in search["restaurants"] for dish in restaurant["matching_dishes"]
                  if dish["price"] >= 175]
        assert dishes, "The smoke scenario requires an open Bengaluru restaurant."
        dish = dishes[0]
        await reject(first, "add_to_cart", "QUANTITY_INVALID", dish_id=dish["id"], quantity=0)
        added = await success(first, "add_to_cart", dish_id=dish["id"])
        assert (await success(second, "view_cart"))["items"] == []
        await reject(second, "update_cart_item", "ITEM_NOT_FOUND", item_id=added["items"][0]["item_id"], quantity=1)
        await reject(first, "update_cart_item", "BUDGET_EXCEEDED",
                     item_id=added["items"][0]["item_id"], quantity=20)
        stale = await success(first, "preview_order")
        await success(first, "update_cart_item", item_id=added["items"][0]["item_id"], quantity=1)
        await reject(first, "place_order", "CART_CHANGED", confirmation_id=stale["confirmation_id"])
        preview = await success(first, "preview_order")
        confirmation = {"confirmation_id": preview["confirmation_id"]}
        await reject(second, "place_order", "CONFIRMATION_INVALID", **confirmation)
        competing = await asyncio.gather(*(call(first, "place_order", **confirmation) for _ in range(2)))
        winners = [result["data"] for result in competing if result["ok"]]
        assert len(winners) == 1, competing
        assert len(await success(first, "get_order_history")) == 1
        order_id = winners[0]["order_id"]
        await reject(first, "place_order", "CONFIRMATION_ALREADY_USED", **confirmation)
        await reject(second, "track_order", "ORDER_NOT_FOUND", order_id=order_id)
        tracked = await success(first, "track_order", order_id=order_id)
        assert tracked["status_history"][0]["status"] == "PLACED"
        assert (await success(first, "cancel_order", order_id=order_id))["status"] == "CANCELLED"
        async with streamablehttp_client(mcp_url, headers=high_value_user) as (reader, writer, _):
            async with ClientSession(reader, writer) as high_value:
                await high_value.initialize()
                await success(high_value, "add_to_cart", dish_id=dish["id"], quantity=20)
                high_preview = await success(high_value, "preview_order")
                assert high_preview["final_payable"] > 2000 and high_preview["requires_additional_confirmation"]
                approval_args = {"confirmation_id": high_preview["confirmation_id"]}
                await reject(high_value, "place_order", "HIGH_VALUE_APPROVAL_REQUIRED", **approval_args)
                await success(high_value, "place_order", high_value_approved=True, **approval_args)

        print(json.dumps({"tools_discovered": len(names), "concurrent_order_count": len(winners),
                          "cross_user_access_blocked": True, "replay_blocked": True,
                          "high_value_approval_required": True, "status": "CANCELLED"}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    asyncio.run(main(parser.parse_args().base_url))
