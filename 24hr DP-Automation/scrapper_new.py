from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service

from webdriver_manager.chrome import ChromeDriverManager
from datetime import datetime

import time
import traceback
import os
import re
import base64
try:
    from PIL import Image, ImageDraw, ImageFont
except Exception:
    Image = None
    ImageDraw = None
    ImageFont = None


def run_report_process(Config_class):

    def _capture_element_via_cdp(driver, element, path):
        try:
            rect = driver.execute_script(
                "const r = arguments[0].getBoundingClientRect(); return {x: r.left, y: r.top, width: r.width, height: r.height, dpr: window.devicePixelRatio || 1};",
                element,
            )

            if not rect or rect.get('width', 0) == 0 or rect.get('height', 0) == 0:
                raise Exception('Element has zero size')

            dpr = rect.get('dpr', 1)
            clip = {
                'x': rect['x'] * dpr,
                'y': rect['y'] * dpr,
                'width': rect['width'] * dpr,
                'height': rect['height'] * dpr,
                'scale': 1,
            }

            result = driver.execute_cdp_cmd('Page.captureScreenshot', {
                'format': 'png',
                'clip': clip,
                'captureBeyondViewport': True,
            })

            data = result.get('data')
            if not data:
                raise Exception('No screenshot data from CDP')

            with open(path, 'wb') as f:
                f.write(base64.b64decode(data))
            return True
        except Exception as e:
            print(f'CDP element screenshot failed: {e}')
            return False

    def _render_table_image(headers, rows, path, threshold=99.5):
        try:
            if Image is None:
                print("Pillow not installed. Install with: pip install pillow")
                return False
        except Exception:
            print("Error checking Pillow availability")
            return False

        try:
            print(f"Rendering table image: headers={headers}, rows_count={len(rows)}")
            print(f"Pillow Image object: {Image}, ImageFont: {ImageFont}")
        except Exception:
            pass

        # High-resolution styling
        try:
            title_font_size = 32
            font_size = 22
            title_font = ImageFont.truetype('arial.ttf', title_font_size)
            font = ImageFont.truetype('arial.ttf', font_size)
        except Exception:
            title_font = ImageFont.load_default()
            font = ImageFont.load_default()

        padding_x = 18
        padding_y = 14
        border = 2
        table_margin = 40
        title_margin = 28

        # Measure column widths
        col_count = max(len(headers), max((len(r) for r in rows), default=0))
        try:
            dummy_img = Image.new('RGB', (10, 10))
            measure_draw = ImageDraw.Draw(dummy_img)
        except Exception as e:
            print(f"Failed to create drawing context: {e}")
            return False

        def _measure_text(text, use_title_font=False):
            chosen_font = title_font if use_title_font else font
            try:
                if hasattr(measure_draw, 'textbbox'):
                    left, top, right, bottom = measure_draw.textbbox((0, 0), text, font=chosen_font)
                    return right - left, bottom - top
                if hasattr(chosen_font, 'getsize'):
                    return chosen_font.getsize(text)
                return chosen_font.getmask(text).size
            except Exception as e:
                print(f"Failed to measure text '{text}': {e}")
            return 80, 30

        col_widths = [0] * col_count
        for i, h in enumerate(headers):
            w, _ = _measure_text(h)
            col_widths[i] = max(col_widths[i], w + 2 * padding_x)
        for r in rows:
            for i, cell in enumerate(r):
                w, _ = _measure_text(cell)
                if i < col_count:
                    col_widths[i] = max(col_widths[i], w + 2 * padding_x)

        title_text = 'Daily DP SLA Trend Report'
        title_width, title_height = _measure_text(title_text, use_title_font=True)
        row_height = _measure_text('Ay')[1] + 2 * padding_y
        table_width = max(sum(col_widths) + (col_count + 1) * border, title_width + 2 * table_margin)
        table_height = (title_height + title_margin +
                        row_height * (1 + max(1, len(rows))) +
                        (len(rows) + 1) * border +
                        table_margin)

        try:
            img = Image.new('RGB', (int(table_width + 2 * table_margin), int(table_height)), 'white')
            draw = ImageDraw.Draw(img)
        except Exception as e:
            print(f"Failed to create image canvas: {e}")
            return False

        image_width = img.width
        content_x = table_margin
        y = table_margin

        # Draw title
        title_x = (image_width - title_width) // 2
        draw.text((title_x, y), title_text, fill='#0b3d91', font=title_font)
        y += title_height + title_margin

        # Draw table outline and header
        highlight_index = None

        def _is_24hrs_dp_pct_header(header):
            if not header:
                return False
            lower = header.lower()
            normalized = re.sub(r'[^a-z0-9]', '', lower)
            if 'received' in lower or 'cnt' in lower or 'count' in lower:
                return False
            if '%' in lower or 'pct' in normalized or 'percent' in normalized:
                if 'dphrs24' in normalized or '24hrsdp' in normalized or '24hrspd' in normalized or ('24' in normalized and 'dp' in normalized):
                    if 'total' not in lower:
                        return True
            if 'dphrs24pct' in normalized:
                return True
            return False

        for idx, header in enumerate(headers):
            if _is_24hrs_dp_pct_header(header):
                highlight_index = idx
                print(f"Detected 24 Hrs DP percentage header in render: {header} at index {idx}")
                break
        if highlight_index is None:
            for idx, header in enumerate(headers):
                lower = (header or '').lower()
                if '24' in lower and 'dp' in lower and '%' in lower and 'total' not in lower:
                    highlight_index = idx
                    print(f"Fallback detected 24 Hrs DP percentage header in render: {header} at index {idx}")
                    break
        if highlight_index is None:
            for idx, header in enumerate(headers):
                if '%' in (header or '') and 'total' not in (header or '').lower():
                    highlight_index = idx
                    break
        if highlight_index is None:
            for idx, header in enumerate(headers):
                if 'sla' in (header or '').lower():
                    highlight_index = idx
                    break

        table_left = content_x
        table_right = content_x + table_width
        table_bottom = y + row_height * (1 + max(1, len(rows))) + (len(rows) + 1) * border
        draw.rectangle([table_left - 2, y - 2, table_right + 2, table_bottom + 2], outline='#b0b7bf', width=3)

        # Header row
        x = table_left
        for ci in range(col_count):
            w = col_widths[ci] if ci < len(col_widths) else 140
            fill_color = '#e8f0fe' if ci != highlight_index else '#d5f2d5'
            draw.rectangle([x, y, x + w, y + row_height], outline='#c1c7d0', fill=fill_color)
            if ci < len(headers):
                draw.text((x + padding_x, y + padding_y), headers[ci], fill='#1e2d3a', font=font)
            x += w + border

        y += row_height + border

        # Rows
        for row_index, r in enumerate(rows):
            x = table_left
            row_fill = '#fbfcff' if row_index % 2 == 0 else '#f4f7fb'
            for ci in range(col_count):
                w = col_widths[ci] if ci < len(col_widths) else 140
                if ci == highlight_index:
                    # Check the value and color accordingly using provided threshold
                    try:
                        cell_value_str = (r[ci] or '').replace('%', '').strip()
                        cell_value = float(cell_value_str)
                        if cell_value < float(threshold):
                            fill_color = '#ffd6d6'  # Light red for values below threshold
                        else:
                            fill_color = '#d9f8d9'  # Light green for values at/above threshold
                    except (ValueError, IndexError):
                        fill_color = '#d9f8d9'  # Default to green if can't parse
                else:
                    fill_color = row_fill
                draw.rectangle([x, y, x + w, y + row_height], outline='#c1c7d0', fill=fill_color)
                if ci < len(r):
                    draw.text((x + padding_x, y + padding_y), r[ci], fill='#1d2430', font=font)
                x += w + border
            y += row_height + border

        try:
            img.save(path)
            print(f"Saved rendered image to {path}")
            return True
        except Exception as e:
            print(f"Failed to save rendered image: {e}")
            return False

    # ---------------- CHROME OPTIONS ----------------

    options = Options()

    # IMPORTANT
    options.page_load_strategy = 'none'

    options.add_argument("--start-maximized")

    options.add_argument("--disable-notifications")

    options.add_argument(
        "--disable-blink-features=AutomationControlled"
    )

    # ---------------- DRIVER ----------------

    driver = webdriver.Chrome(
        service=Service(
            ChromeDriverManager().install()
        ),
        options=options
    )

    wait = WebDriverWait(driver, 30)

    try:

        # ---------------- OPEN WEBSITE ----------------

        print("opening login page..")
        driver.get(Config_class.BASE_URL)
        print("Login page opened")
        
        max_wait = 120
        start_time = time.time()
        while True:
            current_title = driver.title
            print(f"Current page title: '{current_title}'")
            if "Login" in current_title:
                print("Login page detected by title.")
                break
            if time.time() - start_time > max_wait:
                raise Exception(
                    "Login page did not load within 120 seconds"
                )
            time.sleep(2)
            
        print(
            "Current URL:",
            driver.current_url  
        )
        print("Title:", driver.title)

        # ---------------- EMAIL INPUT ----------------


        print("Finding username field...")

        email_input = wait.until(
        EC.presence_of_element_located(
        (By.ID, "username")
    )
)

        print("Username field found")

        email_input.clear()

        email_input.send_keys(
        Config_class.USER
)

        print("Username entered")
        # ---------------- PASSWORD INPUT ----------------
        print("Finding password field...")

        password_input = wait.until(
        EC.presence_of_element_located(
        (
            By.XPATH,
            "//input[@type='password']"
        )
    )
)

        print("Password field found")

        password_input.clear()

        password_input.send_keys(
        Config_class.PASS
)

        print("Password entered")

        # ---------------- LOGIN BUTTON ----------------

        print("Finding login button...")

        login_btn = wait.until(
            EC.element_to_be_clickable(
                (
                    By.XPATH,
                    "//button[contains(text(),'Login')]"
                )
            )
        )

        print("Login button found")

        login_btn.click()

        print("Login successful")

        # ---------------- WAIT AFTER LOGIN ----------------

        time.sleep(15)

        print(
            "After Login URL:",
            driver.current_url
        )
        # ---------------- NAVIGATE ----------------
        driver.get(Config_class.REPORTS_URL)
        print("Reports page loaded")
        # ---------------- SEARCH ----------------
        search_box = wait.until(
            EC.presence_of_element_located(
                (By.XPATH, "//input[@placeholder='Search for a report']")
            )
        )
        search_box.clear()
        search_box.send_keys("Daily DP SLA")
        print("Report searched")
        time.sleep(3)
        # ?? Click report (IMPORTANT STEP)
        wait.until(
            EC.element_to_be_clickable(
                (By.XPATH, "//*[normalize-space(text())='Daily DP SLA']")
            )
        ).click()
        print("Daily DP SLA Report opened successfully")
        # ---------------- REFRESH FIX ----------------
        print("Trying to click report refresh button...")
        refresh_button = None
        try:
            refresh_button = wait.until(
                EC.element_to_be_clickable(
                    (
                        By.XPATH,
                        "//li[starts-with(@id,'refresh-report-')]"
                        " | //div[starts-with(@id,'refresh-report-')]"
                        " | //*[@id[starts-with(.,'refresh-report-')]]"
                    )
                )
            )
        except Exception as exc:
            print(f"Refresh button by dynamic ID not clickable/found: {exc}")

        if refresh_button is None:
            print("Falling back to refresh button search by keyword or icon.")
            refresh_button = wait.until(
                EC.element_to_be_clickable(
                    (
                        By.XPATH,
                        "//button[contains(translate(@title,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'refresh')]"
                        " | //button[contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'refresh')]"
                        " | //li[contains(@class,'icon') and .//img[contains(@src,'refresh') or contains(@class,'icon')]]"
                        " | //*[@role='button' and contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'refresh')]"
                    )
                )
            )

        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", refresh_button)
        time.sleep(1)
        try:
            refresh_button.click()
        except Exception as exc:
            print(f"Refresh click failed, using JS fallback: {exc}")
            driver.execute_script("arguments[0].click();", refresh_button)
        print("Refresh clicked")
        today = datetime.today().strftime("%Y-%m-%d")
        start_input = wait.until(
            EC.element_to_be_clickable((By.XPATH, "//input[@placeholder='Start Date']"))
        )
        driver.execute_script("arguments[0].click();", start_input)
        start_day = wait.until(
            EC.presence_of_element_located((By.XPATH, f"//td[@title='{today}']"))
        )
        driver.execute_script(
            "arguments[0].scrollIntoView({block:'center'});", start_day
        )
        driver.execute_script("arguments[0].click();", start_day)
        print("Start Date ? Today")
        end_input = wait.until(
            EC.element_to_be_clickable((By.XPATH, "//input[@placeholder='End Date']"))
        )
        driver.execute_script("arguments[0].click();", end_input)
        end_day = wait.until(
            EC.presence_of_element_located((By.XPATH, f"//td[@title='{today}']"))
        )
        driver.execute_script(
            "arguments[0].scrollIntoView({block:'center'});", end_day
        )
        driver.execute_script("arguments[0].click();", end_day)
        print("End Date ? Today")
        save_btn = wait.until(
            EC.presence_of_element_located((By.XPATH, "//button[contains(text(),'SAVE')]"))
        )
        driver.execute_script(
            "arguments[0].scrollIntoView({block:'center'});", save_btn
        )
        driver.execute_script("arguments[0].click();", save_btn)
        print("Saved Successfully")
        time.sleep(3)
        wait.until(
            EC.element_to_be_clickable((By.XPATH, "//a[contains(@href,'/dashboards')]") )
        ).click()
        print("Dashboard icon clicked")
        time.sleep(3)
        driver.get("https://reportplus.mizopower.com/dashboards/108")
        print("Dashboard Opened")
        time.sleep(3)
        icons = wait.until(
            EC.presence_of_all_elements_located(
                (By.XPATH, "//div[contains(@class,'header-icons')]")
            )
        )
        print(f"Found {len(icons)} header icons")
        refresh_icon = icons[2]
        driver.execute_script(
            "arguments[0].scrollIntoView({block:'center'});", refresh_icon
        )
        time.sleep(1)
        driver.execute_script("arguments[0].click();", refresh_icon)
        print("Refresh icon clicked successfully")
        wait.until(
            EC.visibility_of_element_located((By.XPATH, "//div[text()='Refresh Reports']"))
        )
        time.sleep(2)
        daily_refresh = wait.until(
            EC.presence_of_element_located((
                By.XPATH,
                "//div[@class='report-refresh-card']"
                "[.//div[contains(normalize-space(),'Daily SAT SLA Report')]]"
                "//div[contains(@class,'report-actions')]"
            ))
        )
        driver.execute_script(
            "arguments[0].scrollIntoView({block:'center'});", daily_refresh
        )
        time.sleep(1)
        driver.execute_script("arguments[0].click();", daily_refresh)
        print("Daily SAT SLA Report refreshed")
        today = datetime.today().strftime("%Y-%m-%d")
        start_input = wait.until(
            EC.element_to_be_clickable((By.XPATH, "//input[@placeholder='Start Date']"))
        )
        driver.execute_script("arguments[0].click();", start_input)
        start_day = wait.until(
            EC.presence_of_element_located((By.XPATH, f"//td[@title='{today}']"))
        )
        driver.execute_script(
            "arguments[0].scrollIntoView({block:'center'});", start_day
        )
        driver.execute_script("arguments[0].click();", start_day)
        print("Start Date ? Today")
        end_input = wait.until(
            EC.element_to_be_clickable((By.XPATH, "//input[@placeholder='End Date']"))
        )
        driver.execute_script("arguments[0].click();", end_input)
        end_day = wait.until(
            EC.presence_of_element_located((By.XPATH, f"//td[@title='{today}']"))
        )
        driver.execute_script(
            "arguments[0].scrollIntoView({block:'center'});", end_day
        )
        driver.execute_script("arguments[0].click();", end_day)
        print("End Date ? Today")
        save_btn = wait.until(
            EC.presence_of_element_located((By.XPATH, "//button[contains(text(),'SAVE')]"))
        )
        driver.execute_script(
            "arguments[0].scrollIntoView({block:'center'});", save_btn
        )
        driver.execute_script("arguments[0].click();", save_btn)
        print("Saved Successfully")
        close_btn = wait.until(
            EC.presence_of_element_located((By.XPATH, "//button[contains(@class,'ant-drawer-close')]"))
        )
        time.sleep(1)
       
        close_btn.click()

        icons = wait.until(
        EC.visibility_of_all_elements_located(
        (By.XPATH, "//div[contains(@class,'header-icons')]")
        )
        )

        print(f"Found {len(icons)} header icons")
        dashboard_icon = icons[3]
        driver.execute_script(
            "arguments[0].scrollIntoView({block:'center'});", dashboard_icon
        )
        time.sleep(1)
        driver.execute_script("arguments[0].click();", dashboard_icon)
        print("Dashboard refreshed")
        refresh_now = wait.until(
            EC.presence_of_element_located((By.XPATH, "//div[text()='Refresh Now']"))
        )
        time.sleep(1)
        refresh_now.click()
        print("Refresh Now clicked")
        icons = wait.until(
            EC.presence_of_all_elements_located(
                (By.XPATH, "//div[contains(@class,'header-icons')]")
            )
        )
        print(f"Found {len(icons)} header icons")
        dashboard_icon = icons[1]
        driver.execute_script(
            "arguments[0].scrollIntoView({block:'center'});", dashboard_icon
        )
        time.sleep(1)
        driver.execute_script("arguments[0].click();", dashboard_icon)
        print("Filter option opened")
        date_btn = wait.until(
            EC.presence_of_element_located((By.XPATH, "//div[contains(text(),'Date')]"))
        )
        time.sleep(1)
        date_btn.click()
        print("Date clicked")
        date_panel = wait.until(
            EC.presence_of_element_located(
                (By.XPATH, "//div[contains(@class,'date-filter-panel-button')]")
            )
        )
        time.sleep(1)
        date_panel.click()
        print("Date panel opened")
        date_filter_options = [
            "//span[contains(normalize-space(.), 'Today')]",
            "//span[contains(normalize-space(.), 'This Day')]",
            "//span[contains(normalize-space(.), 'Current Day')]",
            "//span[contains(normalize-space(.), 'This Week')]"
        ]
        date_option = None
        for xpath in date_filter_options:
            try:
                date_option = wait.until(EC.presence_of_element_located((By.XPATH, xpath)))
                if date_option:
                    break
            except Exception:
                continue
        if date_option is None:
            raise Exception("Unable to locate the date filter option in dashboard controls.")
        time.sleep(1)
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", date_option)
        time.sleep(1)
        driver.execute_script("arguments[0].click();", date_option)
        print(f"Date filter selected: {date_option.text.strip() or 'unknown'}")
        apply_btn = wait.until(
            EC.element_to_be_clickable((By.XPATH, "//div[text()='Apply Filter']"))
        )
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", apply_btn)
        time.sleep(1)
        try:
            apply_btn.click()
        except Exception as exc:
            print(f"Apply Filter click failed, using JS fallback: {exc}")
            driver.execute_script("arguments[0].click();", apply_btn)
        print("Filter applied")
        time.sleep(5)
        try:
            close_btn = wait.until(
            EC.element_to_be_clickable((By.XPATH, "//div[contains(@class,'filter-close')]"))
        )
            close_btn.click()
            print("Drawer closed")
        except Exception as e:
            print("Could not close drawer:", e)
        # Quick pre-scroll nudge: attempt to locate Daily DP SLA Trend heading and scroll it into view
        try:
            heading_candidates = driver.find_elements(By.XPATH, "//*[contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'dp sla') and (contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'daily') or contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'day wise'))]")
            if heading_candidates:
                best = None
                best_top = -1e9
                for el in heading_candidates:
                    try:
                        top = driver.execute_script("return arguments[0].getBoundingClientRect().top + window.pageYOffset;", el)
                        if isinstance(top, (int, float)) and top > best_top:
                            best_top = top
                            best = el
                    except Exception:
                        continue
                if best:
                    try:
                        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", best)
                        driver.execute_script("window.scrollBy(0, -120);")
                        time.sleep(1)
                        print("Pre-scrolled to Daily DP SLA Trend candidate (quick nudge)")
                    except Exception:
                        pass
        except Exception:
            pass
        # After closing the drawer, robustly wait for the Daily DP SLA Trend
        # section or table to render. Poll several times before failing.
        section = None
        end_time = time.time() + 40
        while time.time() < end_time:
            try:
                # Prefer an exact labeled div if present
                cands = driver.find_elements(By.XPATH, "//div[contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'dp sla') and (contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'daily') or contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'day wise'))]")
                if cands:
                    # Prefer an exact title match if present; otherwise choose the
                    # candidate that appears lower on the page (larger bounding top).
                    chosen = None
                    for el in cands:
                        try:
                            txt = (el.text or '').strip().lower()
                            if 'daily dp sla trend' in txt or 'day wise dp sla' in txt or 'day wise block load sla' in txt:
                                chosen = el
                                break
                        except Exception:
                            continue
                    if chosen is None:
                        best_top = -99999
                        for el in cands:
                            try:
                                top = driver.execute_script('return arguments[0].getBoundingClientRect().top;', el)
                                if isinstance(top, (int, float)) and top > best_top:
                                    best_top = top
                                    chosen = el
                            except Exception:
                                continue
                    section = chosen if chosen is not None else cands[0]
                    break

                # Fallback: any table that has headers mentioning 'day' or 'sla'
                table_cands = driver.find_elements(By.XPATH, "//table[.//th[contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'), 'day') or contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'), 'sla')]]")
                if table_cands:
                    section = table_cands[0]
                    break

                # Another fallback: locate rows under a nearby 'day wise' or 'daily dp sla' container
                rows = driver.find_elements(By.XPATH, "//*[contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'day wise') or contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'daily dp sla')]/ancestor::div[1]//table//tbody/tr")
                if rows and len(rows) > 0:
                    try:
                        section = rows[0].find_element(By.XPATH, "./ancestor::table[1]")
                        break
                    except Exception:
                        section = rows[0]
                        break
            except Exception:
                pass
            time.sleep(2)

        if section is None:
            debug_name = f"debug_daily_dp_sla_trend_not_found_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            driver.save_screenshot(debug_name)
            raise Exception(f"Could not find Daily DP SLA Trend section/table after applying filter. Saved debug screenshot: {debug_name}")

        # DIRECT APPROACH: Find the "Daily DP SLA Trend" heading and get the table that follows it directly
        daywise_heading = None
        try:
            daywise_heading = driver.find_element(By.XPATH, "//*[contains(normalize-space(.), 'Daily DP SLA Trend') or contains(normalize-space(.), 'Day Wise DP SLA') or contains(normalize-space(.), 'Day wise DP SLA')]")
            print(f"Found Daily DP SLA Trend heading: {daywise_heading.text}")
        except Exception as e:
            print(f"Could not find Daily DP SLA Trend heading: {e}")
            daywise_heading = section

        # Do NOT expand section to ancestor; just use what we found

        # Try multiple scroll attempts and ensure the element is visible (intersection test)
        for attempt in range(8):
            try:
                # Scroll element's top near viewport top, allow for sticky headers
                driver.execute_script(
                    "var el=arguments[0]; var r=el.getBoundingClientRect(); var top=r.top+window.pageYOffset-120; window.scrollTo({top:top, behavior:'auto'}); return {top:r.top, bottom:r.bottom};",
                    daywise_heading,
                )
                time.sleep(0.8)
                rect = driver.execute_script(
                    "var r=arguments[0].getBoundingClientRect(); return {top:r.top, bottom:r.bottom, vh:(window.innerHeight||document.documentElement.clientHeight)};",
                    daywise_heading,
                )
                # intersect check: any part of element is within viewport
                intersects = (rect['bottom'] > 0 and rect['top'] < rect['vh'])
                if intersects:
                    print(f"Daily DP SLA Trend heading intersects viewport on attempt {attempt+1}: top={rect['top']}, bottom={rect['bottom']}, vh={rect['vh']}")
                    break
            except Exception:
                pass
            time.sleep(0.5)
        else:
            print("Daily DP SLA Trend heading not visible after scroll attempts; continuing anyway")

        # Get the table directly following the Daily DP SLA Trend heading
        def _matches_dp_sla_table(table_element):
            try:
                header_cells = table_element.find_elements(By.XPATH, ".//thead//tr[1]/*[self::th or self::td]")
                if not header_cells:
                    header_cells = table_element.find_elements(By.XPATH, ".//tr[1]/*[self::th or self::td]")
                headers_text = [ (hc.text or hc.get_attribute('textContent') or '').strip().lower() for hc in header_cells ]
                if not headers_text:
                    return False
                normalized = [re.sub(r'[^a-z0-9]', '', h) for h in headers_text]
                if any('dphrs24' in h or '24dp' in h or 'dptotal' in h or 'date' in h and 'devices' in normalized for h in normalized):
                    return True
                if any('24' in h and 'dp' in h and '%' in hdr for h, hdr in zip(normalized, headers_text)):
                    return True
                if 'date' in normalized and 'devices' in normalized and any('24' in h and 'dp' in h for h in normalized):
                    return True
                desired_headers = {'date', 'devices', '24hrsdp', '24hrsdpreceived', '24hrsdp%','24hrsdppercent', 'totaldp', 'totaldppct'}
                if desired_headers.intersection(set(normalized)) and len(normalized) >= 4:
                    return True
                return False
            except Exception:
                return False

        def _choose_best_table(tables):
            for t in tables:
                if _matches_dp_sla_table(t):
                    return t
            return tables[0] if tables else None

        table = None
        try:
            table_candidates = []
            if daywise_heading is not None:
                table_candidates = daywise_heading.find_elements(By.XPATH, "following::table")
            if not table_candidates and section is not None:
                table_candidates = section.find_elements(By.XPATH, ".//table")
            if table_candidates:
                table = _choose_best_table(table_candidates)
                print(f"Found {len(table_candidates)} tables; selected one for Daily DP SLA Trend")
            else:
                print("No HTML <table> element found inside section; using section text fallback")
        except Exception as e:
            print(f"Could not search for HTML tables inside section: {e}")
            print("Proceeding with section text fallback for Daily DP SLA Trend")

        if table is not None:
            print("Using HTML table for extraction")
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", table)
            time.sleep(2)
            print("HTML table found - scrolling to center")

            rows = table.find_elements(By.XPATH, ".//tbody/tr")
            print(f"Daily DP SLA Trend table row count: {len(rows)}")
            if len(rows) == 0:
                debug_name = f"debug_daily_dp_sla_trend_rows_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                driver.save_screenshot(debug_name)
                raise Exception(
                    f"Expected at least 1 row in the Daily DP SLA Trend table, found {len(rows)}. Saved debug screenshot: {debug_name}"
                )

            header_cells = table.find_elements(By.XPATH, ".//thead//tr[1]/*[self::th or self::td]")
            if not header_cells:
                header_cells = table.find_elements(By.XPATH, ".//tr[1]/*[self::th or self::td]")

            headers_raw = [ (hc.text or hc.get_attribute('textContent') or '').strip() for hc in header_cells ]
            print(f"Detected table headers: {headers_raw}")

            def _normalize_header_for_image(header):
                normalized = re.sub(r'[^a-z0-9]', '', (header or '').lower())
                mapping = {
                    'measuredate': 'Date',
                    'date': 'Date',
                    'installedmetercnt': 'Devices',
                    'installedmetercount': 'Devices',
                    'devices': 'Devices',
                    'dphrs24cnt': '24 Hrs DP Received',
                    'dphrs24pct': '24 Hrs DP [%]',
                    'dptotal': 'Total DP Received',
                    'dptotalpct': 'Total DP [%]',
                    '24hrdpreceived': '24 Hrs DP Received',
                    '24hrspct': '24 Hrs DP [%]',
                    '24hrspdpercent': '24 Hrs DP [%]',
                    'totaldpreceived': 'Total DP Received',
                    'totaldppct': 'Total DP [%]'
                }
                return mapping.get(normalized, header)

            headers = [ _normalize_header_for_image(h) for h in headers_raw ]
            print(f"Normalized headers for image: {headers}")

            today_display = datetime.today().strftime("%d-%m-%Y")
            date_candidates = [today, today_display, datetime.today().strftime("%Y/%m/%d"), datetime.today().strftime("%d/%m/%Y")]
            current_date_row = None
            for row_idx, row in enumerate(rows):
                cells = row.find_elements(By.XPATH, ".//td")
                cell_texts = [ (c.text or c.get_attribute('textContent') or '').strip() for c in cells ]
                if any(dc.lower() in (ct or '').lower() for ct in cell_texts for dc in date_candidates):
                    current_date_row = row
                    print(f"Found current date row at row {row_idx + 1}: {cell_texts}")
                    break
            if current_date_row is None and len(rows) == 1 and rows[0].find_elements(By.XPATH, ".//td"):
                print("Only one row found; assuming it is the current date row for extraction")
                current_date_row = rows[0]

            if current_date_row is not None:
                search_rows = [current_date_row]
            else:
                print("Current date row was not found in table; searching all rows.")
                search_rows = rows

            dphrs24_index = None
            ls12_index = None
            def _is_24hrs_dp_pct_header(header):
                if not header:
                    return False
                lower = header.lower()
                normalized = re.sub(r'[^a-z0-9]', '', lower)
                if 'received' in lower or 'cnt' in lower or 'count' in lower or 'total' in lower:
                    return False
                if 'pct' in normalized or '%' in lower or 'percent' in normalized:
                    if 'dphrs24' in normalized or '24hrsdp' in normalized or '24hrspd' in normalized or ('24' in normalized and 'dp' in normalized):
                        return True
                if 'dphrs24pct' in normalized:
                    return True
                return False

            for idx, h in enumerate(headers):
                if _is_24hrs_dp_pct_header(h):
                    dphrs24_index = idx
                    break
                if 'ls12' in (h or '').strip().lower():
                    ls12_index = idx
                    break

            sla_text = None
            search_index = dphrs24_index if dphrs24_index is not None else ls12_index
            if search_index is not None:
                for row_idx, row in enumerate(search_rows):
                    cells = row.find_elements(By.XPATH, ".//td")
                    if len(cells) > search_index:
                        candidate = (cells[search_index].text or cells[search_index].get_attribute('textContent') or '').strip()
                        if candidate and '%' in candidate:
                            sla_text = candidate
                            header_name = headers[search_index] if search_index < len(headers) else f"column {search_index+1}"
                            print(f"Found {header_name} value in row {row_idx + 1}, column {search_index + 1}: {sla_text}")
                            break
                    if cells and search_index is not None:
                        first_cell_text = (cells[0].text or cells[0].get_attribute('textContent') or '').strip().lower()
                        if ('dphrs24' in first_cell_text or 'ls 12' in first_cell_text) and len(cells) > search_index:
                            candidate = (cells[search_index].text or cells[search_index].get_attribute('textContent') or '').strip()
                            if candidate:
                                sla_text = candidate
                                print(f"Found label row; extracted value: {sla_text}")
                                break

            if sla_text is None and current_date_row is not None:
                cells = current_date_row.find_elements(By.XPATH, ".//td")
                if cells:
                    candidate = (cells[0].text or cells[0].get_attribute('textContent') or '').strip()
                    if candidate and '%' in candidate:
                        sla_text = candidate
                        print(f"Extracted SLA from current-date row first cell: {sla_text}")

            if sla_text is None:
                if search_index is not None:
                    print(f"{headers[search_index] if search_index < len(headers) else 'Specified SLA column'} not found in table headers/rows; falling back to row 3 first column")
                else:
                    print("No matching SLA column found in headers; falling back to row 3 first column")
                if len(rows) < 3:
                    debug_name = f"debug_daywise_dp_sla_rows_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                    driver.save_screenshot(debug_name)
                    raise Exception(
                        f"Expected at least 3 rows in the Day wise DP SLA table, found {len(rows)}. Saved debug screenshot: {debug_name}"
                    )
                row_cell = rows[2].find_element(By.XPATH, ".//td[1]")
                sla_text = (row_cell.text or row_cell.get_attribute('textContent') or '').strip()
                print(f"Fallback third row first column value: {sla_text}")
                if not sla_text:
                    debug_name = f"debug_daywise_dp_sla_empty_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                    driver.save_screenshot(debug_name)
                    raise Exception(
                        f"Found the third row but could not read text. Saved debug screenshot: {debug_name}"
                    )

            sla_value = float(sla_text.replace('%', '').strip())

            # Ensure screenshots folder exists
            screenshot_folder = "screenshots"
            os.makedirs(screenshot_folder, exist_ok=True)

            # Build a clean HTML table from the same `table` we selected earlier
            # and render it. Use the already-normalized `headers` variable so the
            # image shows the expected column names (do NOT overwrite `headers`).
            print("Extracting table text to build clean snapshot...")
            # rows_data: gather visible tbody rows (keep `headers` as normalized above)
            rows_data = []
            for r in table.find_elements(By.XPATH, ".//tbody/tr"):
                cells = r.find_elements(By.XPATH, ".//td")
                rows_data.append([ (c.text or c.get_attribute('textContent') or '').strip() for c in cells ])

            screenshot_name = os.path.join(screenshot_folder, f"daywise_dp_sla_{today}.png")
            try:
                ok = _render_table_image(headers, rows_data, screenshot_name, Config_class.SLA_THRESHOLD)
                if ok:
                    print(f"Rendered table image saved: {screenshot_name}")
                else:
                    print("Pillow not available or render failed; falling back to CDP/element/full-page screenshots")
                    try:
                        success = _capture_element_via_cdp(driver, table, screenshot_name)
                    except Exception:
                        success = driver.save_screenshot(screenshot_name)
            except Exception as exc:
                print(f"Failed to render table image: {exc}; falling back to CDP/element/full-page screenshots")
                try:
                    success = _capture_element_via_cdp(driver, table, screenshot_name)
                except Exception:
                    success = driver.save_screenshot(screenshot_name)
        else:
            print("No HTML table available; parsing section text for Daily DP SLA Trend")
            section_text = (section.text or '').strip()
            print(f"Section text preview: {section_text[:300]}")
            import re

            lines = [ln.strip() for ln in section_text.splitlines() if ln.strip()]
            start_idx = 0
            for idx, ln in enumerate(lines):
                if 'daily dp sla trend' in ln.lower() or 'day wise dp sla' in ln.lower() or 'daywise dp sla' in ln.lower() or 'daily dp sla' in ln.lower():
                    start_idx = idx
                    break
            lines = lines[start_idx:]

            headers = ['Date', 'Devices', '24 Hrs DP Received', '24 Hrs DP [%]', 'Total DP Received', 'Total DP [%]']
            row_values = []
            for idx, ln in enumerate(lines):
                if re.match(r'^\d{2}-\d{2}-\d{4}$', ln):
                    values = [ln]
                    for next_ln in lines[idx+1:idx+6]:
                        if next_ln:
                            values.append(next_ln)
                        if len(values) >= len(headers):
                            break
                    if len(values) >= len(headers):
                        row_values = values[:len(headers)]
                        break

            screenshot_folder = "screenshots"
            os.makedirs(screenshot_folder, exist_ok=True)
            screenshot_name = os.path.join(screenshot_folder, f"daywise_dp_sla_{today}.png")

            if row_values:
                try:
                    sla_value = float(row_values[3].replace('%', '').strip())
                except Exception:
                    match = re.search(r"(\d+(?:\.\d+)?)\s*%", ' '.join(row_values))
                    if not match:
                        match = re.search(r"(\d+(?:\.\d+)?)\s*%", section_text)
                    if match:
                        sla_value = float(match.group(1))
                    else:
                        sla_value = 0.0
                rows_data = [row_values]
                try:
                    ok = _render_table_image(headers, rows_data, screenshot_name, Config_class.SLA_THRESHOLD)
                    if ok:
                        print(f"Rendered fallback table image saved: {screenshot_name}")
                    else:
                        print("Pillow render failed for fallback; saving section screenshot")
                        try:
                            success = _capture_element_via_cdp(driver, section, screenshot_name)
                        except Exception:
                            success = driver.save_screenshot(screenshot_name)
                except Exception as exc:
                    print(f"Fallback rendering failed: {exc}; saving section screenshot")
                    try:
                        success = _capture_element_via_cdp(driver, section, screenshot_name)
                    except Exception:
                        success = driver.save_screenshot(screenshot_name)
            else:
                print("Could not parse table row values from section text; searching for percent fallback")
                match = re.search(r"(\d+(?:\.\d+)?)\s*%", section_text)
                if not match:
                    debug_name = f"debug_daily_dp_sla_trend_text_fallback_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                    driver.save_screenshot(debug_name)
                    raise Exception(f"Could not parse Daily DP SLA Trend values from section text. Saved debug screenshot: {debug_name}")
                sla_value = float(match.group(1))
                headers = ['DPHrs24Pct']
                rows_data = [[f"{sla_value}%"]]
                try:
                    ok = _render_table_image(headers, rows_data, screenshot_name, Config_class.SLA_THRESHOLD)
                    if ok:
                        print(f"Rendered fallback percent image saved: {screenshot_name}")
                    else:
                        print("Pillow render failed for fallback percent; saving section screenshot")
                        try:
                            success = _capture_element_via_cdp(driver, section, screenshot_name)
                        except Exception:
                            success = driver.save_screenshot(screenshot_name)
                except Exception as exc:
                    print(f"Fallback percent rendering failed: {exc}; saving section screenshot")
                    try:
                        success = _capture_element_via_cdp(driver, section, screenshot_name)
                    except Exception:
                        success = driver.save_screenshot(screenshot_name)

        if sla_value >= Config_class.SLA_THRESHOLD:
            print(f"SLA at or above threshold ({sla_value}%), normal report will be sent.")
        else:
            print(f"SLA below threshold ({sla_value}%), failure report email will be sent immediately.")
            
        screenshot_name = os.path.abspath(screenshot_name)

        print(f"Absolute screenshot path: {screenshot_name}")    

        return screenshot_name, sla_value
    except Exception as e:
        print("Error inside scrapper:", e)
        print(traceback.format_exc())
        raise
    finally:
        driver.quit()
