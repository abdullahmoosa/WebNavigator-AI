import os
import re
import io
import time
import argparse
import base64
from typing import List, Dict, Optional, Tuple, Set
from urllib.parse import urlparse, quote_plus

from PIL import Image
from rich import print
from playwright.sync_api import sync_playwright, Page

# ---- load ONLY OPENAI_API_KEY from .env (no other keys) ----
try:
    from dotenv import dotenv_values
    _vals = dotenv_values()
    if _vals.get("OPENAI_API_KEY") and not os.getenv("OPENAI_API_KEY"):
        os.environ["OPENAI_API_KEY"] = _vals["OPENAI_API_KEY"]
except Exception:
    # dotenv is optional; if missing and user uses OpenAI provider, they'll need the env var set.
    pass

# LangChain LLMs
from langchain_ollama import ChatOllama
from langchain.schema import HumanMessage

# Optional OpenAI backend (only used when selected)
_HAS_OPENAI = False
try:
    from langchain_openai import ChatOpenAI  # noqa: F401
    _HAS_OPENAI = True
except Exception:
    _HAS_OPENAI = False

# ==========================
# Constants / defaults
# ==========================
os.environ.setdefault("LC_LOG_LEVEL", "warn")
OLLAMA_BASE = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434")

DDG_HTML1 = "https://html.duckduckgo.com/html/?q="
DDG_HTML2 = "https://duckduckgo.com/html/?q="
DDG_LITE  = "https://lite.duckduckgo.com/lite/?q="

# ==========================
# Utils
# ==========================
def extract_domain(u: str) -> str:
    try:
        net = urlparse(u).netloc.lower()
        parts = net.split(".")
        if len(parts) >= 2:
            return ".".join(parts[-2:])
        return net
    except Exception:
        return ""

def extract_tld(domain: str) -> str:
    parts = (domain or "").split(".")
    return parts[-1] if parts else ""

def expected_entity_from_query(q: str) -> Optional[str]:
    m = re.search(r"\bof\s+([A-Z][A-Za-z\-\s]+?)(?:\b\d{2,4}\b|$)", q)
    if m:
        ent = m.group(1).strip()
        ent = re.sub(r"\b\d{2,4}\b", "", ent).strip()
        return ent
    caps = re.findall(r"\b([A-Z][a-zA-Z\-]+)\b", q)
    return caps[-1] if caps else None

def parse_csv_list(s: str) -> List[str]:
    return [x.strip().lower() for x in s.split(",") if x.strip()]

def screenshot_png(page: Page, max_side: int = 1280) -> bytes:
    png = page.screenshot(full_page=True, type="png")
    im = Image.open(io.BytesIO(png)).convert("RGB")
    w, h = im.size
    scale = max(w, h) / max_side if max(w, h) > max_side else 1.0
    if scale > 1.0:
        im = im.resize((int(w / scale), int(h / scale)))
    out = io.BytesIO()
    im.save(out, format="PNG", optimize=True)
    return out.getvalue()

def visible_texts(page: Page, selector: str, limit: int = 30) -> List[Tuple[int, str]]:
    items = []
    loc = page.locator(selector)
    count = min(loc.count(), limit)
    for i in range(count):
        try:
            txt = loc.nth(i).inner_text(timeout=1200).strip()
            txt = re.sub(r"\s+", " ", txt)
            if txt:
                items.append((i, txt[:160]))
        except Exception:
            continue
    return items

def ddg_results(page: Page, limit: int = 12) -> List[Dict]:
    """Return [{'title': str, 'href': str}] for DDG HTML/Lite SERP."""
    items: List[Dict] = []
    sels = ["a.result__a", "td.result-link a"]  # html + lite
    for sel in sels:
        loc = page.locator(sel)
        count = min(loc.count(), limit)
        for i in range(count):
            try:
                a = loc.nth(i)
                title = a.inner_text(timeout=1200).strip()
                href = a.get_attribute("href") or ""
                if title and href:
                    items.append({"title": title, "href": href})
            except Exception:
                continue
        if items:
            break
    return items

def entity_in_text(entities: List[str], text: str) -> bool:
    if not entities:
        return True
    t = text.lower()
    return any(e.lower() in t for e in entities)

def choose_best_result(
    results: List[Dict],
    entities: List[str],
    prefer_domains: Set[str],
    prefer_tlds: Set[str],
    avoid_domains: Set[str],
) -> Optional[int]:
    """
    Score SERP entries:
      +10 if domain in prefer_domains
      +6  if TLD   in prefer_tlds
      +5  if title contains any entity
      -8  if domain in avoid_domains
    Highest score wins; tie -> topmost.
    """
    best_idx, best_score = None, -10**9
    for i, r in enumerate(results):
        title, href = r.get("title", ""), r.get("href", "")
        dom = extract_domain(href)
        tld = extract_tld(dom)
        score = 0
        if dom in prefer_domains:
            score += 10
        if tld in prefer_tlds:
            score += 6
        if entity_in_text(entities, title):
            score += 5
        if dom in avoid_domains:
            score -= 8
        if score > best_score:
            best_idx, best_score = i, score
    return best_idx if best_idx is not None else (0 if results else None)

def first_paragraph_text_wikipedia(page: Page) -> Optional[str]:
    try:
        paras = page.locator("div.mw-parser-output > p:not(.mw-empty-elt)")
        if paras and paras.count() > 0:
            for i in range(min(paras.count(), 6)):
                p = paras.nth(i)
                if p.is_visible():
                    txt = p.inner_text().strip()
                    if txt and len(txt) > 40:
                        return txt
        p_alt = page.locator("p").first
        if p_alt and p_alt.is_visible():
            txt = p_alt.inner_text().strip()
            if txt and len(txt) > 40:
                return txt
    except Exception:
        pass
    return None

def generic_page_snippet(page: Page) -> Optional[str]:
    selectors = [
        "main p", "article p", "section p",
        "div#content p", "div[role='main'] p", "p"
    ]
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if loc and loc.is_visible():
                txt = loc.inner_text().strip()
                if txt and len(txt) > 60:
                    return txt
        except Exception:
            continue
    return None

def try_extract_answer(page: Page, entities: List[str], prefer_domains: Set[str]) -> Optional[str]:
    url = page.url
    dom = extract_domain(url)
    try:
        page.evaluate("window.scrollTo(0,0);"); time.sleep(0.12)
    except Exception:
        pass

    if "wikipedia.org" in url:
        fp = first_paragraph_text_wikipedia(page)
        if fp and entity_in_text(entities, fp):
            return fp

    snippet = generic_page_snippet(page)
    if snippet and entity_in_text(entities, snippet):
        return snippet

    # If preferred domain, accept heading evidence
    try:
        if dom in prefer_domains:
            h1 = page.locator("h1").first
            if h1 and h1.is_visible():
                ht = h1.inner_text().strip()
                if ht and entity_in_text(entities, ht):
                    return snippet or ht
    except Exception:
        pass
    return None

# ==========================
# LLM factories
# ==========================
def make_chat_model(provider: str, model: str, temperature: float):
    provider = (provider or "ollama").lower()
    if provider == "ollama":
        return ChatOllama(model=model, base_url=OLLAMA_BASE, temperature=temperature)
    elif provider == "openai":
        if not _HAS_OPENAI:
            raise RuntimeError("langchain-openai is not installed. pip install langchain-openai")
        if not os.getenv("OPENAI_API_KEY"):
            raise RuntimeError("OPENAI_API_KEY not set. Put it in .env or your environment.")
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(model=model, temperature=temperature)
    else:
        raise ValueError(f"Unknown provider: {provider}")

def vision_message(prompt: str, b64_png: str):
    # Works with both Ollama-vision (QwenVL) and OpenAI vision models in LangChain
    return [
        HumanMessage(content=[
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": b64_png}},
        ])
    ]

# ==========================
# Multi-model clients (late-bound)
# ==========================
controller_llm = None
vision_llm = None

def need_vision(page: Page, step: int = 0) -> bool:
    """Call vision when page offers little DOM signal OR we're on a form page."""
    try:
        link_count = page.locator("a:visible").count()
        input_count = page.locator("input:visible, textarea:visible, [contenteditable='true']").count()
        # Use vision if: few links/inputs OR we have form fields (to help identify them)
        return (link_count < 3 and input_count < 1) or (input_count > 0 and step <= 3)
    except Exception:
        return False

def read_screen_with_vlm(page: Page) -> str:
    png = page.screenshot(full_page=False, type="png")  # viewport only to save bandwidth
    b64 = "data:image/png;base64," + base64.b64encode(png).decode()
    prompt = (
        "You see a webpage screenshot. Describe visible form fields, buttons, or navigation elements. "
        "In <=30 words, identify key input fields by their labels/placeholders "
        "(e.g., 'From address field at top', 'Weight input', 'Get Quote button'). "
        "Be specific about field locations and labels."
    )
    try:
        resp = vision_llm.invoke(vision_message(prompt, b64))
        return (resp.content or "").strip()
    except Exception as e:
        return f"(vision unavailable: {e})"

# ==========================
# Controller (text-only)
# ==========================
ACTION_GRAMMAR = """
You must output exactly ONE line in this set:
- ACTION: CLICK_LINK[<index>]
- ACTION: CLICK_BUTTON[<text_or_index>]
- ACTION: SCROLL[up|down]
- ACTION: TYPE_IN[<css>, <text>]
- ACTION: PRESS[<Key>]
- ACTION: HALT

Rules:
- If you see form fields (inputs) that match the task requirements, use TYPE_IN to fill them.
- For address fields: TYPE_IN will automatically handle autocomplete dropdowns (no extra action needed).
- Popups/modals are automatically closed - just continue with the task.
- Use CLICK_BUTTON to click submit, continue, get quotes, or other action buttons.
- Only use CLICK_LINK when navigation to another page is required.
- Avoid clicking links whose href is empty or '#'.
- Use SCROLL[down] to see more content if needed.
- Use HALT only when the task is fully completed (e.g., form submitted, quote displayed).
- NEVER halt on empty pages or pages with unfilled forms.
"""

def get_input_details(page: Page, limit: int = 8) -> List[Dict]:
    """Get input fields with their actual selectors."""
    fields = []
    try:
        loc = page.locator("input:visible, textarea:visible")
        count = min(loc.count(), limit)
        for i in range(count):
            try:
                elem = loc.nth(i)
                field_id = elem.get_attribute("id") or ""
                field_name = elem.get_attribute("name") or ""
                field_type = elem.get_attribute("type") or "text"
                placeholder = elem.get_attribute("placeholder") or ""
                aria_label = elem.get_attribute("aria-label") or ""
                
                # Build a good selector
                if field_id:
                    selector = f"#{field_id}"
                elif field_name:
                    selector = f"[name='{field_name}']"
                else:
                    selector = f"input:nth-of-type({i+1})"
                
                label = placeholder or aria_label or field_name or field_id or f"input-{i}"
                fields.append({"index": i, "selector": selector, "label": label, "type": field_type})
            except Exception:
                continue
    except Exception:
        pass
    return fields

def controller_decide(url: str, entities: List[str], page: Page, task: str = "", vision_hint: Optional[str]=None, filled_fields: Optional[Set[str]]=None) -> str:
    if filled_fields is None:
        filled_fields = set()
    
    links = visible_texts(page, "a:visible", limit=12)
    input_details = get_input_details(page, limit=8)
    buttons = visible_texts(page, "button:visible, [role='button']:visible", limit=6)
    
    # Mark which fields are already filled and count required fields
    filled_status = []
    required_fields = ['ups-ship-from', 'ups-ship-to', 'ups-ship-weight', 'ups-ship-length', 'ups-ship-width', 'ups-ship-height']
    filled_count = 0
    required_count = 0
    
    for d in input_details:
        try:
            elem = page.locator(d['selector']).first
            value = elem.input_value(timeout=1000) if elem.count() > 0 else ""
            status = "✓ FILLED" if value else "EMPTY"
            filled_status.append(f"[{d['index']}] {d['selector']} ({d['label']}) - {status}")
            
            # Check if this is a required field
            is_required = any(req in d['selector'] for req in required_fields)
            if is_required:
                required_count += 1
                if value:
                    filled_count += 1
        except Exception:
            filled_status.append(f"[{d['index']}] {d['selector']} ({d['label']}) - EMPTY")
    
    link_block = "\n".join([f"[{i}] {t}" for i, t in links]) or "(no links)"
    inp_block  = "\n".join(filled_status) or "(no inputs)"
    btn_block  = "\n".join([f"[{i}] {t}" for i, t in buttons]) or "(no buttons)"
    hint_line  = f"\nVision hint: {vision_hint}" if vision_hint else ""
    ent_line   = ", ".join(entities) if entities else "(none)"
    task_block = f"\nTask:\n{task}\n" if task else ""
    
    # Check if all required fields are filled
    all_required_filled = (required_count > 0 and filled_count >= required_count)
    completion_note = f"\n🎯 IMPORTANT: All {required_count} required fields are FILLED! Now use CLICK_BUTTON to click 'Get Quotes'." if all_required_filled else ""

    prompt = f"""URL: {url}
Entities: {ent_line}
Top visible links:
{link_block}

Input fields (with fill status):
{inp_block}

Buttons:
{btn_block}
{hint_line}{task_block}{completion_note}

IMPORTANT: 
- Look at field status: EMPTY fields need filling, ✓ FILLED fields are done.
- When using TYPE_IN, use the EXACT selector shown (e.g., TYPE_IN[#ups-ship-weight, 2]).
- After all required fields are ✓ FILLED, you MUST use CLICK_BUTTON to submit (look for "Get Quotes" in buttons list).
- Do NOT fill the same field twice - check if already ✓ FILLED.
- If you don't see the right field, use SCROLL[down] to find it.
- Do NOT halt until the form is submitted and results are visible.

{ACTION_GRAMMAR}
Respond with exactly one ACTION line."""
    resp = controller_llm.invoke([HumanMessage(content=prompt)])
    text = (resp.content or "").strip()
    m = re.search(r"^ACTION:\s*(.+)$", text, flags=re.IGNORECASE | re.MULTILINE)
    return f"ACTION: {m.group(1).strip()}" if m else "ACTION: SCROLL[down]"

# ==========================
# Deterministic search driver
# ==========================
def deterministic_search_and_open(
    page: Page,
    query: str,
    entities: List[str],
    prefer_domains: Set[str],
    prefer_tlds: Set[str],
    avoid_domains: Set[str],
) -> bool:
    """Direct URL search. Return True if a result page was opened."""
    urls = [DDG_HTML1 + quote_plus(query), DDG_LITE + quote_plus(query), DDG_HTML2 + quote_plus(query)]
    for u in urls:
        try:
            page.goto(u, wait_until="load", timeout=45000)
            res = ddg_results(page, limit=12)
            if not res:
                continue
            best = choose_best_result(res, entities, prefer_domains, prefer_tlds, avoid_domains)
            if best is None:
                best = 0
            target = None
            for sel in ["a.result__a", "td.result-link a"]:
                loc = page.locator(sel)
                if loc.count() > best:
                    target = loc.nth(best)
                    break
            if not target:
                continue
            target.scroll_into_view_if_needed(timeout=6000)
            target.click(timeout=20000)
            page.wait_for_load_state("domcontentloaded", timeout=25000)
            return True
        except Exception:
            continue
    return False

# ==========================
# Main
# ==========================
def run(
    query: str,
    goal: str,
    entity: Optional[str],
    prefer_domains: Set[str],
    prefer_tlds: Set[str],
    avoid_domains: Set[str],
    controller_provider: str,
    controller_model: str,
    vision_provider: str,
    vision_model: str,
    use_vision: bool,
    headless: bool,
    viewport_w: int,
    viewport_h: int,
    max_steps: int = 40,
    slow_mo: int = 200,
    task: str = "",
):
    global controller_llm, vision_llm

    entities = [entity] if entity else []
    print(f"[controller] {controller_provider}:{controller_model}")
    if use_vision:
        print(f"[vision]     {vision_provider}:{vision_model}")
    else:
        print(f"[vision]     disabled")
    print(f"[entities]   {', '.join(entities) if entities else '(none)'}")
    print(f"[prefer]     domains={sorted(list(prefer_domains)) or '[]'}, tlds={sorted(list(prefer_tlds)) or '[]'}")
    print(f"[avoid]      domains={sorted(list(avoid_domains)) or '[]'}")
    print(f"[browser]    headless={headless}, viewport=({viewport_w}x{viewport_h}), slow_mo={slow_mo}ms")

    # Build LLMs
    controller_llm = make_chat_model(controller_provider, controller_model, temperature=0.2)
    vision_llm = make_chat_model(vision_provider, vision_model, temperature=0.1) if use_vision else None

    play = sync_playwright().start()
    browser = play.chromium.launch(headless=headless, slow_mo=slow_mo)
    page = browser.new_page(viewport={"width": viewport_w, "height": viewport_h})

    try:
        # 1) Direct navigation to target URL (skip search for demo)
        target_url = "https://www.ups.com/us/en/shipping/quote"
        print(f"[driver] Navigating directly to {target_url}…")
        try:
            page.goto(target_url, wait_until="load", timeout=45000)
            time.sleep(2)  # Allow page to settle
            print(f"[driver] Successfully loaded page")
        except Exception as e:
            print(f"[driver] Failed to load target URL: {e}")
            # Fall back to search if direct navigation fails
            print("[driver] Falling back to search…")
            ok = deterministic_search_and_open(page, query, entities, prefer_domains, prefer_tlds, avoid_domains)
            if not ok:
                print("[driver] Search also failed. Exiting.")
                return

        # 2) Controller loop (minimal)
        print("[controller] Taking over…")
        repeated_action = None
        repeat_count = 0

        filled_fields = set()  # Track which fields we've already filled
        
        for step in range(1, max_steps + 1):
            url = page.url
            print(f" step={step} url={url}")

            # Close popups only once at step 3 (after filling addresses, before package info)
            if step == 3:
                try:
                    # Try ESC key to dismiss any modal
                    page.keyboard.press("Escape")
                    print("  [popup] Pressed ESC to dismiss any modal")
                    time.sleep(0.8)
                except Exception:
                    pass

            # opportunistic extract each step (again safe for tasks)
            ans = try_extract_answer(page, entities, prefer_domains)
            if ans:
                print("\n[ANSWER]\n" + ans[:1200] + ("..." if len(ans) > 1200 else ""))

            hint = read_screen_with_vlm(page) if (use_vision and vision_llm and need_vision(page, step)) else None
            decision = controller_decide(url, entities, page, task=task, vision_hint=hint, filled_fields=filled_fields)
            print("  decision ->", decision)

            # loop guard - compare full decision to catch actual repeats
            if decision == repeated_action:
                repeat_count += 1
            else:
                repeated_action, repeat_count = decision, 0

            if repeat_count >= 3:
                # If stuck repeating, try something different
                if "TYPE_IN" in decision:
                    print("  [guard] repetitive TYPE_IN detected; trying SCROLL[down]")
                    decision = "ACTION: SCROLL[down]"
                elif "SCROLL" in decision:
                    print("  [guard] repetitive SCROLL detected; trying CLICK_BUTTON")
                    decision = "ACTION: CLICK_BUTTON[0]"
                else:
                    print("  [guard] repetitive action detected; forcing SCROLL[down]")
                    decision = "ACTION: SCROLL[down]"
                repeat_count = 0  # Reset after breaking loop

            # Execute minimal actions with hash-link guard
            try:
                if decision.upper().startswith("ACTION: HALT"):
                    print("  [done] controller requested HALT")
                    break

                elif decision.upper().startswith("ACTION: SCROLL["):
                    direction = re.search(r"SCROLL\[(up|down)\]", decision, flags=re.I)
                    dy = 1200 if (direction and direction.group(1).lower() == "down") else -1200
                    page.mouse.wheel(0, dy)
                    time.sleep(0.3)

                elif decision.upper().startswith("ACTION: CLICK_BUTTON["):
                    target = re.search(r"CLICK_BUTTON\[(.+?)\]", decision, flags=re.I).group(1).strip()
                    # Try to find button by text or index
                    try:
                        if target.isdigit():
                            idx = int(target)
                            btn = page.locator("button:visible, [role='button']:visible").nth(idx)
                        else:
                            # Try to find by text content
                            btn = page.locator(f"button:visible:has-text('{target}'), [role='button']:visible:has-text('{target}')").first
                        
                        # Check if this is the "Get Quotes" button
                        btn_text = btn.inner_text(timeout=2000).lower() if btn.count() > 0 else ""
                        is_submit_button = any(keyword in btn_text for keyword in ['get quotes', 'calculate', 'submit', 'continue'])
                        
                        btn.scroll_into_view_if_needed(timeout=6000)
                        btn.click(timeout=15000)
                        time.sleep(2.0)
                        
                        # If we clicked a submit button, wait for page change and then halt
                        if is_submit_button:
                            print("  [submit] Clicked submit button, waiting for results...")
                            time.sleep(3.0)  # Wait for results to load
                            print("  [complete] Form submitted! Halting to let user take over.")
                            break  # Exit the loop
                    except Exception as e:
                        print(f"  [button-click-error] {e}")
                        page.mouse.wheel(0, 800)
                        time.sleep(0.2)

                elif decision.upper().startswith("ACTION: CLICK_LINK["):
                    idx = int(re.search(r"CLICK_LINK\[(\d+)\]", decision, flags=re.I).group(1))
                    # find a non-hash target starting from idx, moving forward
                    clicked = False
                    total = page.locator("a:visible").count()
                    for k in range(idx, min(idx + 6, total)):
                        a = page.locator("a:visible").nth(k)
                        href = a.get_attribute("href") or ""
                        if href.strip() == "" or href.strip().startswith("#"):
                            continue
                        a.scroll_into_view_if_needed(timeout=6000)
                        a.click(timeout=20000)
                        page.wait_for_load_state("domcontentloaded", timeout=20000)
                        clicked = True
                        break
                    if not clicked:
                        print("  [guard] no valid link at/after index; scrolling instead")
                        page.mouse.wheel(0, 1000)
                        time.sleep(0.2)

                elif decision.upper().startswith("ACTION: TYPE_IN["):
                    inside = re.search(r"TYPE_IN\[(.+)\]", decision, flags=re.I).group(1)
                    if "," in inside:
                        sel, text = inside.split(",", 1)
                        sel = sel.strip()
                        text = re.sub(r"^['\"]|['\"]$", "", text.strip())
                        # If the policy placeholder is used, inject the main query
                        if text.lower() in {"text", "", "<text>"}:
                            text = query
                        
                        print(f"  [typing] Filling {sel} with '{text[:50]}...'")
                        
                        # Fill the field
                        page.fill(sel, text, timeout=12000)
                        filled_fields.add(sel)  # Track this field
                        time.sleep(1.0)  # Wait for autocomplete dropdown
                        
                        # Try to select first autocomplete suggestion
                        # Common selectors for Google Places autocomplete or similar dropdowns
                        autocomplete_selectors = [
                            ".pac-item:first-child",  # Google Places API
                            ".pac-item-query:first-child",
                            "[role='option']:first-child",
                            ".autocomplete-item:first-child",
                            "li.suggestion:first-child",
                            ".dropdown-item:first-child"
                        ]
                        
                        clicked_suggestion = False
                        for ac_sel in autocomplete_selectors:
                            try:
                                suggestion = page.locator(ac_sel)
                                if suggestion.count() > 0 and suggestion.first.is_visible(timeout=2000):
                                    suggestion.first.click(timeout=3000)
                                    clicked_suggestion = True
                                    print(f"  [autocomplete] Selected first suggestion using {ac_sel}")
                                    time.sleep(0.5)
                                    break
                            except Exception:
                                continue
                        
                        # If no autocomplete found, try pressing ArrowDown + Enter
                        if not clicked_suggestion:
                            try:
                                page.keyboard.press("ArrowDown")
                                time.sleep(0.3)
                                page.keyboard.press("Enter")
                                time.sleep(0.5)
                                print("  [autocomplete] Used arrow key navigation")
                            except Exception:
                                pass
                    else:
                        page.keyboard.press("Enter")
                        time.sleep(0.5)

                elif decision.upper().startswith("ACTION: PRESS["):
                    key = re.search(r"PRESS\[(.+)\]", decision, flags=re.I).group(1).strip()
                    page.keyboard.press(key)
                    if key.lower() == "enter":
                        page.wait_for_load_state("domcontentloaded", timeout=20000)

                else:
                    page.mouse.wheel(0, 1000); time.sleep(0.2)

            except Exception as e:
                print(f"  [exec-error] {e}")

        else:
            print("[controller] Reached step limit without a confident answer.")

    finally:
        # Keep browser open for user to interact
        print("\n" + "="*60)
        print("✅ Agent completed! Browser is ready for you.")
        print("="*60)
        input("\nPress ENTER to close the browser and exit...")
        try:
            browser.close()
        finally:
            play.stop()

# ==========================
# CLI (no .env overrides, except OPENAI_API_KEY)
# ==========================
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", default="ups create shipment")
    parser.add_argument("--goal", default="Open UPS create-a-shipment and complete the form, then show the summary.")
    parser.add_argument("--entity", default="")
    parser.add_argument("--task", default="", help="Compact instructions / payload to execute after navigation")

    # Preferences (runtime steer)
    parser.add_argument("--prefer-domains", default="", help="Comma-separated domains to prefer (e.g., ups.com)")
    parser.add_argument("--prefer-tlds",    default="", help="Comma-separated TLDs to prefer (e.g., com,org,gov)")
    parser.add_argument("--avoid-domains",  default="", help="Comma-separated domains to avoid")

    # Providers / models
    parser.add_argument("--controller-provider", default="ollama", choices=["ollama", "openai"])
    parser.add_argument("--controller-model",    default="llama3.1:8b-instruct-q4_K_M")
    parser.add_argument("--vision-provider",     default="ollama", choices=["ollama", "openai"])
    parser.add_argument("--vision-model",        default="qwen2.5vl:7b")
    parser.add_argument("--no-vision", action="store_true", help="Disable vision completely")

    # Browser/runtime
    parser.add_argument("--headless", action="store_true", help="Run browser headless")
    parser.add_argument("--viewport-w", type=int, default=1280)
    parser.add_argument("--viewport-h", type=int, default=900)
    parser.add_argument("--steps", type=int, default=40)
    parser.add_argument("--slow_mo", type=int, default=200)

    args = parser.parse_args()

    ent = args.entity.strip() or expected_entity_from_query(args.query)

    prefer_domains = set(parse_csv_list(args.prefer_domains))
    prefer_tlds    = set([t.lstrip(".") for t in parse_csv_list(args.prefer_tlds)])
    avoid_domains  = set(parse_csv_list(args.avoid_domains))

    use_vision = not args.no_vision

    print(f"Using controller={args.controller_provider}:{args.controller_model}, vision={'disabled' if not use_vision else f'{args.vision_provider}:{args.vision_model}'}")
    run(
        query=args.query,
        goal=args.goal,
        entity=ent,
        prefer_domains=prefer_domains,
        prefer_tlds=prefer_tlds,
        avoid_domains=avoid_domains,
        controller_provider=args.controller_provider,
        controller_model=args.controller_model,
        vision_provider=args.vision_provider,
        vision_model=args.vision_model,
        use_vision=use_vision,
        headless=args.headless,
        viewport_w=args.viewport_w,
        viewport_h=args.viewport_h,
        max_steps=args.steps,
        slow_mo=args.slow_mo,
        task=args.task,
    )
