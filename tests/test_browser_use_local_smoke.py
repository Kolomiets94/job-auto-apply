"""Offline Browser Use + Chromium smoke test using only synthetic form data.

No model/API credentials, external URLs, candidate data, or form submission.
"""
import asyncio
from urllib.parse import quote


def test_browser_use_can_fill_local_synthetic_text_field():
    async def run():
        from browser_use.browser.browser import Browser, BrowserConfig
        from browser_use.browser.context import BrowserContextConfig

        browser = Browser(
            config=BrowserConfig(headless=True, disable_security=False)
        )
        context = None
        try:
            context = await browser.new_context(
                config=BrowserContextConfig(disable_security=False)
            )
            page_html = """
            <!doctype html>
            <html><body>
              <form>
                <label for="full-name">Full name</label>
                <input id="full-name" name="full_name" type="text">
                <button type="submit">Submit</button>
              </form>
            </body></html>
            """
            await context.navigate_to(
                "data:text/html;charset=utf-8," + quote(page_html)
            )
            # Browser Use populates its selector map when state is collected.
            await context.get_state()
            selector_map = await context.get_selector_map()
            field = next(
                node for node in selector_map.values()
                if node.tag_name.lower() == "input"
                and node.attributes.get("name") == "full_name"
            )
            assert field.is_visible
            assert field.attributes.get("type") == "text"

            # Exercise the same Browser Use field-fill primitive as the adapter.
            await context._input_text_element_node(
                field, "Synthetic Test Candidate"
            )
            page = await context.get_current_page()
            assert await page.locator("#full-name").input_value() == (
                "Synthetic Test Candidate"
            )
        finally:
            if context is not None:
                await context.close()
            await browser.close()

    asyncio.run(run())
