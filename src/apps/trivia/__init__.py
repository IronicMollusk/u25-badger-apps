# Trivia App for Tufty 2350 Badge
# History trivia questions from Open Trivia Database

from badgeware import run, screen, brushes, shapes, PixelFont, io, file_exists, State
from urllib.urequest import urlopen
import json
import random
import gc
import network
import sys

API_URL = "https://opentdb.com/api.php?amount=10&category=23&difficulty=medium&type=multiple"
DATA_FILE = "/trivia_questions.json"

# Colors
BG_COLOR = brushes.color(20, 20, 40)
TEXT_COLOR = brushes.color(255, 255, 255)
CORRECT_COLOR = brushes.color(50, 200, 50)
INCORRECT_COLOR = brushes.color(200, 50, 50)
BUTTON_LABELS = brushes.color(150, 150, 150)

# App state
questions = []
_task = None
_state = "loading"
q_index = 0
score = 0
_selected = None
_loading_msg = ""
_feedback_until = 0
_is_correct = False

# WiFi
WIFI_TIMEOUT = 60
WIFI_PASSWORD = None
WIFI_SSID = None
wlan = None
_ticks_start = None
_connected = False

def init():
    """Initialize app - load font and setup screen"""
    global _ticks_start
    try:
        screen.font = PixelFont.load("/system/assets/fonts/ark.ppf")
        screen.antialias = 2
    except Exception:
        pass
    _ticks_start = io.ticks

def get_connection_details():
    """Try to load WiFi credentials from /system/secrets.py"""
    global WIFI_SSID, WIFI_PASSWORD
    sys.path.insert(0, "/system")
    try:
        from secrets import WIFI_SSID as SSID, WIFI_PASSWORD as PWD
        WIFI_SSID = SSID
        WIFI_PASSWORD = PWD
    except Exception:
        WIFI_SSID = None
        WIFI_PASSWORD = None
    finally:
        try:
            if sys.path and sys.path[0] == "/system":
                sys.path.pop(0)
        except Exception:
            pass
    return bool(WIFI_SSID and WIFI_PASSWORD)

def wlan_start():
    """Connect to WiFi - non-blocking"""
    global wlan, _ticks_start, _connected, WIFI_SSID, WIFI_PASSWORD
    if _connected:
        return True
    if wlan is None:
        wlan = network.WLAN(network.STA_IF)
        wlan.active(True)
        if wlan.isconnected():
            _connected = True
            return True
        if WIFI_SSID and WIFI_PASSWORD:
            try:
                wlan.connect(WIFI_SSID, WIFI_PASSWORD)
            except Exception:
                pass
    _connected = wlan.isconnected()
    current = io.ticks
    if current - _ticks_start < WIFI_TIMEOUT * 1000:
        return _connected
    return _connected

def async_fetch_to_disk(url, file, force_update=False):
    """Download data from URL to file - generator for async operation"""
    global _loading_msg
    resp = None
    try:
        if not force_update and file_exists(file):
            _loading_msg = "Using cached questions"
            return
        if not wlan_start():
            _loading_msg = "WiFi not connected"
            return
        resp = urlopen(url)
        buf = bytearray(512)
        total = 0
        with open(file, "wb") as f:
            while True:
                try:
                    read = resp.readinto(buf)
                    if not read:
                        break
                    f.write(buf[:read])
                    total += read
                except AttributeError:
                    chunk = resp.read(512)
                    if not chunk:
                        break
                    f.write(chunk)
                    total += len(chunk)
                _loading_msg = f"Downloading {total}B"
                yield
        _loading_msg = f"Downloaded {total}B"
        yield
    except Exception:
        _loading_msg = "Download failed"
        return
    finally:
        try:
            if resp:
                resp.close()
        except Exception:
            pass

def unescape_html(text):
    """Unescape HTML entities - manual implementation for MicroPython"""
    if not text:
        return ""
    # Manual character-by-character replacement (MicroPython doesn't have .replace())
    result = []
    i = 0
    while i < len(text):
        if text[i:i+6] == "&quot;":
            result.append('"')
            i += 6
        elif text[i:i+6] == "&#039;":
            result.append("'")
            i += 6
        elif text[i:i+5] == "&amp;":
            result.append("&")
            i += 5
        elif text[i:i+4] == "&lt;":
            result.append("<")
            i += 4
        elif text[i:i+4] == "&gt;":
            result.append(">")
            i += 4
        else:
            result.append(text[i])
            i += 1
    return "".join(result)

def load_questions(force=False):
    """Load and parse trivia questions - generator for async operation"""
    global questions, _loading_msg, _state
    _loading_msg = "Loading questions..."
    
    # Download questions
    try:
        gen = async_fetch_to_disk(API_URL, DATA_FILE, force_update=force)
        if gen:
            for _ in gen:
                yield
    except Exception:
        _loading_msg = "Download error"
        yield
        return

    # Parse JSON
    try:
        with open(DATA_FILE, "r") as f:
            content = f.read()
        
        data = json.loads(content)
        
        if not data:
            _loading_msg = "Empty response"
            questions = []
            yield
            return
        
        # Check response code (use direct dict access - no .get() in MicroPython)
        try:
            response_code = data["response_code"]
        except KeyError:
            response_code = None
            
        if response_code is not None and response_code != 0:
            if response_code == 5:
                _loading_msg = "Rate limited. Wait 5+ seconds"
            else:
                _loading_msg = f"API error {response_code}"
            questions = []
            yield
            return
        
        # Get results array
        try:
            results = data["results"]
        except KeyError:
            _loading_msg = "No results in response"
            questions = []
            yield
            return
        
        if not results:
            _loading_msg = "Empty results"
            questions = []
            yield
            return

        # Process each question
        items = []
        for entry in results:
            try:
                if not entry:
                    continue
                
                # Get question and answers (direct dict access)
                qtext = unescape_html(entry["question"])
                correct = unescape_html(entry["correct_answer"])
                incorrect = entry["incorrect_answers"]
                
                if not isinstance(incorrect, list):
                    incorrect = []
                
                # Unescape incorrect answers
                incorrect = [unescape_html(ans) for ans in incorrect]
                
                if not correct:
                    continue
                
                # Build and shuffle choices
                choices = [correct] + incorrect
                order = list(range(len(choices)))
                
                # Fisher-Yates shuffle (MicroPython doesn't have random.shuffle)
                for idx in range(len(order) - 1, 0, -1):
                    j = random.randint(0, idx)
                    order[idx], order[j] = order[j], order[idx]
                
                shuffled = [choices[j] for j in order]
                answer_index = shuffled.index(correct) if correct in shuffled else 0
                
                items.append({
                    "question": qtext,
                    "choices": shuffled,
                    "answer": answer_index
                })
            except Exception:
                # Skip malformed entries
                continue

        questions = items
        
        if len(questions) == 0:
            _loading_msg = "No valid questions found"
        else:
            _loading_msg = f"Loaded {len(questions)} questions"
        
        gc.collect()
        
    except OSError:
        _loading_msg = "File error"
        questions = []
    except ValueError:
        _loading_msg = "Invalid JSON"
        questions = []
    except Exception:
        _loading_msg = "Parse error"
        questions = []
    
    yield

def handle_choice(choice_index):
    """Process user's answer selection"""
    global _state, _selected, score, _feedback_until, _is_correct
    if not questions or q_index >= len(questions):
        return
    q = questions[q_index]
    _selected = choice_index
    _is_correct = (choice_index == q["answer"])
    if _is_correct:
        score += 1
    _state = "feedback"
    _feedback_until = io.ticks + 2000

def wrap_text(text, max_width):
    """Wrap text to fit within max_width"""
    words = text.split()
    lines = []
    current_line = []
    for word in words:
        test_line = " ".join(current_line + [word])
        try:
            width, _ = screen.measure_text(test_line)
            if width <= max_width:
                current_line.append(word)
            else:
                if current_line:
                    lines.append(" ".join(current_line))
                current_line = [word]
        except Exception:
            # Fallback if measure_text fails
            if len(test_line) * 5 <= max_width:
                current_line.append(word)
            else:
                if current_line:
                    lines.append(" ".join(current_line))
                current_line = [word]
    if current_line:
        lines.append(" ".join(current_line))
    return lines

def draw_loading():
    """Draw loading screen"""
    screen.brush = BG_COLOR
    screen.clear()
    screen.brush = TEXT_COLOR
    title = "History Trivia"
    try:
        tw, _ = screen.measure_text(title)
        screen.text(title, 80 - tw // 2, 20)
    except Exception:
        screen.text(title, 30, 20)
    msg = _loading_msg or "Loading..."
    lines = wrap_text(msg, 150)
    y = 50
    for line in lines:
        try:
            lw, _ = screen.measure_text(line)
            screen.text(line, 80 - lw // 2, y)
        except Exception:
            screen.text(line, 10, y)
        y += 12
    screen.brush = BUTTON_LABELS
    screen.text("B: Back to Menu", 10, 108)

def draw_question():
    """Draw question and answer choices"""
    if not questions or q_index >= len(questions):
        return
    screen.brush = BG_COLOR
    screen.clear()
    q = questions[q_index]
    
    # Header - more compact
    screen.brush = TEXT_COLOR
    header = f"Q{q_index + 1}/{len(questions)}  Score: {score}"
    try:
        hw, _ = screen.measure_text(header)
        screen.text(header, 80 - hw // 2, 3)
    except Exception:
        screen.text(header, 5, 3)
    
    # Question text - more lines with tighter spacing
    lines = wrap_text(q["question"], 155)
    y = 15
    # Show up to 5 lines instead of 3, with 9px spacing instead of 10px
    for line in lines[:5]:
        try:
            lw, _ = screen.measure_text(line)
            screen.text(line, 80 - lw // 2, y)
        except Exception:
            screen.text(line, 3, y)
        y += 9
    
    # Answer choices - moved down and more compact
    y = 62
    btns = ["A:", "B:", "C:", "Down:"]
    for i, choice in enumerate(q["choices"]):
        # Allow slightly longer text before truncating
        dc = choice[:28] + "..." if len(choice) > 28 else choice
        screen.text(f"{btns[i]} {dc}", 3, y)
        y += 11

def draw_feedback(selected):
    """Draw feedback after answering"""
    if not questions or q_index >= len(questions):
        return
    screen.brush = BG_COLOR
    screen.clear()
    q = questions[q_index]
    if _is_correct:
        screen.brush = CORRECT_COLOR
        result = "CORRECT!"
    else:
        screen.brush = INCORRECT_COLOR
        result = "INCORRECT"
    try:
        rw, _ = screen.measure_text(result)
        screen.text(result, 80 - rw // 2, 25)
    except Exception:
        screen.text(result, 50, 25)
    screen.brush = TEXT_COLOR
    ans = q["choices"][q["answer"]]
    lines = wrap_text(f"Answer: {ans}", 155)
    y = 45
    for line in lines[:4]:
        try:
            lw, _ = screen.measure_text(line)
            screen.text(line, 80 - lw // 2, y)
        except Exception:
            screen.text(line, 3, y)
        y += 10
    score_text = f"Score: {score}/{q_index + 1}"
    try:
        sw, _ = screen.measure_text(score_text)
        screen.text(score_text, 80 - sw // 2, 95)
    except Exception:
        screen.text(score_text, 50, 95)

def draw_done():
    """Draw final score screen"""
    screen.brush = BG_COLOR
    screen.clear()
    screen.brush = TEXT_COLOR
    title = "Quiz Complete!"
    try:
        tw, _ = screen.measure_text(title)
        screen.text(title, 80 - tw // 2, 15)
    except Exception:
        screen.text(title, 30, 15)
    total = len(questions) if questions else 0
    pct = int((score / total * 100)) if total > 0 else 0
    score_text = f"Final Score: {score}/{total}"
    pct_text = f"{pct}%"
    y = 40
    for text in [score_text, pct_text]:
        try:
            tw, _ = screen.measure_text(text)
            screen.text(text, 80 - tw // 2, y)
        except Exception:
            screen.text(text, 40, y)
        y += 15
    if pct >= 80:
        msg = "Excellent!"
        screen.brush = CORRECT_COLOR
    elif pct >= 60:
        msg = "Good job!"
    else:
        msg = "Keep practicing!"
    try:
        mw, _ = screen.measure_text(msg)
        screen.text(msg, 80 - mw // 2, 70)
    except Exception:
        screen.text(msg, 50, 70)
    screen.brush = BUTTON_LABELS
    screen.text("A: New Questions", 10, 95)
    screen.text("C: Retry Same", 10, 105)
    screen.text("B: Menu", 100, 105)

def update():
    """Main update loop - called every frame"""
    global _task, _state, q_index, score, _selected, _ticks_start, _connected, _loading_msg, questions
    pressed = io.pressed
    
    if _state == "loading" and _task is None:
        if not get_connection_details():
            _loading_msg = "Missing WiFi credentials"
        else:
            if wlan_start():
                _task = load_questions(force=not file_exists(DATA_FILE))
            else:
                _loading_msg = "Connecting to WiFi..."
    
    if _task:
        try:
            next(_task)
        except StopIteration:
            _task = None
            if questions:
                q_index = 0
                score = 0
                _state = "question"
    
    # Input handling
    if _state == "loading":
        if io.BUTTON_B in pressed:
            return "/system/apps/menu"
    elif _state == "question":
        if io.BUTTON_A in pressed:
            handle_choice(0)
        elif io.BUTTON_B in pressed:
            handle_choice(1)
        elif io.BUTTON_C in pressed:
            handle_choice(2)
        elif io.BUTTON_DOWN in pressed:
            handle_choice(3)
    elif _state == "feedback":
        if pressed or io.ticks >= _feedback_until:
            _selected = None
            q_index += 1
            if q_index >= len(questions):
                _state = "done"
            else:
                _state = "question"
    elif _state == "done":
        if io.BUTTON_A in pressed:
            # Fetch NEW questions (force update)
            q_index = 0
            score = 0
            _state = "loading"
            _task = None
            _ticks_start = io.ticks
            _connected = False
            # Force new fetch by triggering load with force=True
            if wlan_start():
                _task = load_questions(force=True)
        elif io.BUTTON_C in pressed:
            # Retry same questions
            q_index = 0
            score = 0
            if questions:
                _state = "question"
            else:
                _state = "loading"
                _task = None
                _ticks_start = io.ticks
        elif io.BUTTON_B in pressed:
            return "/system/apps/menu"
    
    # Drawing
    if _state == "loading":
        draw_loading()
    elif _state == "question":
        draw_question()
    elif _state == "feedback":
        draw_feedback(_selected)
    elif _state == "done":
        draw_done()

def on_exit():
    """Cleanup when exiting app"""
    global wlan
    try:
        if wlan:
            wlan.active(False)
    except Exception:
        pass
    gc.collect()

if __name__ == "__main__":
    run(update)