#!/usr/bin/env python3

# (C) 2025 dualshock-tools
#
# This script analyzes the source files to find translation strings and compares
# them with the language files to identify:
# - Strings that are used in code but missing from one or more translation files
# - Strings that are in translation files but no longer used in code
#
# The script extracts translation strings from:
# - HTML files: elements with ds-i18n class
# - JavaScript files: l() function calls
# - JavaScript files: HTML embedded in strings with ds-i18n class
#
# The script automatically ignores commented-out code:
# - HTML comments (<!-- ... -->)
# - JavaScript single-line comments (// ...)
# - JavaScript multi-line comments (/* ... */)
# JavaScript is tokenized (see scan_js), so quotes, '//' or '/*' inside strings
# and regex literals do not confuse the extraction.
#
# Usage:
#   python3 scripts/check_translations.py           # Normal output
#   python3 scripts/check_translations.py --verbose # Show excluded strings
#   python3 scripts/check_translations.py --compact # Compact output (no language details)
#   python3 scripts/check_translations.py --json    # Output in JSON format

import os
import re
import json
import sys
from pathlib import Path

# Check for flags
VERBOSE = '--verbose' in sys.argv or '-v' in sys.argv
JSON_OUTPUT = '--json' in sys.argv
COMPACT = '--compact' in sys.argv

# Directories to scan
ROOT_DIR = Path(".")
LANG_DIR = ROOT_DIR / "lang"
JS_DIR = ROOT_DIR / "js"
TEMPLATES_DIR = ROOT_DIR / "templates"

# Special keys that are not in source code
SPECIAL_KEYS = {".authorMsg", ".title"}

# Patterns to exclude from translation checks (CSS selectors, technical strings, etc.)
EXCLUDE_PATTERNS = [
    r'^\.[\w-]+$',  # CSS class selectors like .alert, .hide
    r'^#[\w-]+$',  # CSS ID selectors
    r'^[\w-]+\.[\w-]+$',  # CSS compound selectors like circle.ds-touch
    r'^path,rect,circle',  # SVG element lists
    r'^\\x[0-9a-fA-F]+$',  # Hex escape sequences
    r'^[\x00-\x1f]+$',  # Decoded control characters (e.g. '\x00' padding)
]

# Whitelist of strings that are in language files but should be ignored by unused check
# These strings may be used dynamically, in comments, or reserved for future use
WHITELIST_UNUSED = {
    "30th Anniversary",
    "Astro Bot",
    "Chroma Indigo",
    "Chroma Pearl",
    "Chroma Teal",
    "Cobalt Blue",
    "Cosmic Red",
    "Fortnite",
    "Galactic Purple",
    "God of War Ragnarok",
    "Grey Camouflage",
    "Midnight Black",
    "Nova Pink",
    "Spider-Man 2",
    "Starlight Blue",
    "Sterling Silver",
    "The Last of Us",
    "Volcanic Red",
    "White",
    "God of War 20th Anniversary",
    "Icon Blue Limited Edition",
    "Astro Bot Joyful Limited Edition",
    "Marathon Limited Edition",
    "Genshin Impact Limited Edition",
    "007 First Light Limited Edition",
    "Monster Hunter Wilds Limited Edition",
    "Ghost of Yōtei Gold Limited Edition",
    "Ghost of Yōtei Black Limited Edition",
    "Grand Theft Auto VI Black Limited Edition",
    "Grand Theft Auto VI White Limited Edition",
    "Marvel’s Wolverine Battle Yellow Limited Edition",
    "Marvel’s Wolverine Adamantium Limited Edition",
    "Gran Turismo Limited Edition",

    "Sony DualShock 4 V1",
    "Sony DualShock 4 V2",

    "Calibration in progress",
    "Continue",
    "Start",
    "Initializing...",
    "Sampling...",
    "left module",
    "right module",
    "Your device might not be a genuine Sony controller. If it is not a clone then please report this issue.",

    "Adaptive Trigger",
    "Haptic Vibration",
    "Headphone Jack",
    "Lights",
    "Speaker",
    "USB Connector",
}


def should_exclude_string(text):
    """Check if a string should be excluded from translation checks."""
    for pattern in EXCLUDE_PATTERNS:
        if re.match(pattern, text):
            return True
    return False

_SIMPLE_JS_ESCAPES = {
    'n': '\n', 't': '\t', 'r': '\r', 'b': '\b', 'f': '\f', 'v': '\v', '0': '\0',
}

def unescape_js_string(raw):
    """Decode backslash escapes in a raw JavaScript string body.

    The translation key is the value the string has at runtime, so \\' becomes ',
    \\" becomes ", \\\\ becomes \\, and \\xNN / \\uNNNN become the corresponding characters.
    """
    def replace(match):
        esc = match.group(1)
        if esc[0] == 'x':
            return chr(int(esc[1:], 16))
        if esc[0] == 'u':
            return chr(int(esc[1:].strip('{}'), 16))
        if esc == '\n':
            return ''  # line continuation
        return _SIMPLE_JS_ESCAPES.get(esc, esc)  # \' \" \` \\ and unknown escapes → the char itself

    return re.sub(r'\\(x[0-9a-fA-F]{2}|u\{[0-9a-fA-F]+\}|u[0-9a-fA-F]{4}|\n|.)', replace, raw, flags=re.DOTALL)

# Characters and keywords after which a '/' starts a regular expression literal
# rather than a division (good enough for the code in this repository).
_REGEX_PRECEDERS = set('(,=:[!&|?{};+-*%<>~^')
_REGEX_KEYWORDS = {'return', 'typeof', 'case', 'do', 'else', 'in', 'of', 'new',
                   'delete', 'void', 'throw', 'yield', 'await'}


def scan_js(src):
    """Tokenize JavaScript just enough to tell code, comments and literals apart.

    Returns (code, literals):
        - code: a copy of src with the same length (so offsets and line numbers
          stay valid) where comments and the text of string/template literals are
          replaced by spaces. Quote characters and the code inside template
          ${...} placeholders are kept, so l(...) calls can be searched in it
          without being fooled by '//' in URLs, '/*' in strings, apostrophes, etc.
        - literals: dict start offset → (quote, raw_body, end offset), where start
          is the offset of the opening quote and end the offset after the closing one.
          raw_body is the text between the quotes, escapes not decoded.
    """
    n = len(src)
    out = list(src)
    literals = {}

    def blank(a, b):
        for k in range(a, b):
            if out[k] != '\n':
                out[k] = ' '

    def scan_code(i, stop_at_brace):
        depth = 0
        last = ''  # last significant token, used to tell a regex from a division
        while i < n:
            c = src[i]
            if c == '/' and src.startswith('//', i):
                j = src.find('\n', i)
                j = n if j < 0 else j
                blank(i, j)
                i = j
            elif c == '/' and src.startswith('/*', i):
                j = src.find('*/', i + 2)
                j = n if j < 0 else j + 2
                blank(i, j)
                i = j
            elif c in '"\'':
                j = i + 1
                while j < n and src[j] != c and src[j] != '\n':
                    j += 2 if src[j] == '\\' else 1
                literals[i] = (c, src[i + 1:j], j + 1)
                blank(i + 1, j)
                i, last = j + 1, '"'
            elif c == '`':
                j = scan_template(i + 1)
                literals[i] = (c, src[i + 1:j - 1], j)
                i, last = j, '"'
            elif c == '/' and (last == '' or last in _REGEX_PRECEDERS or last in _REGEX_KEYWORDS):
                j, in_class = i + 1, False
                while j < n and src[j] != '\n' and (src[j] != '/' or in_class):
                    if src[j] == '\\':
                        j += 1
                    elif src[j] == '[':
                        in_class = True
                    elif src[j] == ']':
                        in_class = False
                    j += 1
                blank(i + 1, j)
                i, last = j + 1, ')'
            elif c.isalnum() or c in '_$':
                j = i
                while j < n and (src[j].isalnum() or src[j] in '_$'):
                    j += 1
                i, last = j, src[i:j]
            elif c.isspace():
                i += 1
            else:
                if c == '{':
                    depth += 1
                elif c == '}':
                    if depth == 0 and stop_at_brace:
                        return i + 1
                    depth -= 1
                i, last = i + 1, c
        return n

    def scan_template(i):
        """Scan a template literal body starting at i; return the offset after the closing backtick."""
        text_start = i
        while i < n:
            c = src[i]
            if c == '\\':
                i += 2
            elif c == '`':
                blank(text_start, i)
                return i + 1
            elif src.startswith('${', i):
                blank(text_start, i)
                i = scan_code(i + 2, stop_at_brace=True)
                text_start = i
            else:
                i += 1
        blank(text_start, n)
        return n

    scan_code(0, stop_at_brace=False)
    return ''.join(out), literals


# l(...) and this.l(...); \b keeps 'l' from being the end of a longer name (e.g. .html)
L_CALL_START = re.compile(r'(?:this\.)?\bl\s*\(\s*')


def find_l_calls(src):
    """Yield (offset, text) for every l() call whose argument is a constant string.

    The argument may be a single literal or several literals joined with '+'.
    Calls with a dynamic argument (a variable, or a template literal with ${...})
    are skipped: their strings must be whitelisted.
    """
    code, literals = scan_js(src)
    for match in L_CALL_START.finditer(code):
        i, parts = match.end(), []
        while i in literals:
            quote, raw, end = literals[i]
            if quote == '`' and '${' in raw:
                parts = None
                break
            parts.append(unescape_js_string(raw))
            i = end
            while i < len(code) and code[i].isspace():
                i += 1
            if i < len(code) and code[i] == '+':
                i += 1
                while i < len(code) and code[i].isspace():
                    i += 1
                continue
            break
        if parts and i < len(code) and code[i] == ')':
            yield match.start(), ''.join(parts)


# An element with the ds-i18n class inside a JS string. The quotes around the class
# attribute may be escaped (class=\"ds-i18n\") when the string uses the same quote.
HTML_I18N_IN_JS = re.compile(
    r'<(\w+)[^>]*class=\\?["\'](?:[^"\'\\]|\\(?!["\']))*\bds-i18n\b[^>]*>(.*?)</\1>', re.DOTALL)

def find_html_files():
    """Find all HTML files in the project."""
    html_files = []
    # Root HTML files
    html_files.extend(ROOT_DIR.glob("*.html"))
    # Template HTML files
    html_files.extend(TEMPLATES_DIR.glob("*.html"))
    return html_files

def find_js_files():
    """Find all JavaScript files in the js directory."""
    js_files = []
    js_files.extend(JS_DIR.glob("**/*.js"))
    return js_files

def extract_ds_i18n_strings(html_files):
    """Extract strings from elements with ds-i18n class in HTML files.

    Automatically ignores HTML comments (<!-- ... -->) before extraction.
    """
    strings = {}  # Changed to dict to track locations

    # Pattern to match elements with ds-i18n class and extract their content
    # This handles various HTML structures including multi-line content
    # Match opening tag with ds-i18n class, then capture content until closing tag
    pattern = r'<(\w+)[^>]*class="[^"]*ds-i18n[^"]*"[^>]*>(.*?)</\1>'

    for html_file in html_files:
        try:
            with open(html_file, 'r', encoding='utf-8') as f:
                content = f.read()
                lines = content.split('\n')

                # Remove HTML comments before processing
                # This regex handles both single-line and multi-line comments
                content = re.sub(r'<!--.*?-->', '', content, flags=re.DOTALL)

                # Find all matches (DOTALL flag allows . to match newlines)
                matches = re.finditer(pattern, content, re.DOTALL)
                for match in matches:
                    text = match.group(2)

                    # Skip if contains complex nested HTML tags
                    # Allow simple formatting tags like <b>, <i>, <em>, <strong>, <span>
                    if '<' in text and '>' in text:
                        # Check if it contains only simple formatting tags
                        # Remove simple formatting tags temporarily to check for other HTML
                        text_without_simple_tags = re.sub(r'</?(?:b|i|em|strong|span)>', '', text)
                        if '<' in text_without_simple_tags:
                            # Contains other HTML elements (complex content), skip it
                            continue
                        # Otherwise, keep the original text with simple formatting tags

                    if text:
                        # Calculate line and column number
                        line_num = content[:match.start()].count('\n') + 1
                        col_num = match.start() - content[:match.start()].rfind('\n')

                        # Store location info
                        if text not in strings:
                            strings[text] = []
                        strings[text].append({
                            'file': str(html_file),
                            'line': line_num,
                            'col': col_num
                        })

        except Exception as e:
            print(f"Error reading {html_file}: {e}")

    return strings

def _add_location(strings, text, js_file, src, offset):
    line_num = src.count('\n', 0, offset) + 1
    col_num = offset - src.rfind('\n', 0, offset)
    strings.setdefault(text, []).append({'file': str(js_file), 'line': line_num, 'col': col_num})

def extract_l_function_strings(js_files):
    """Extract strings passed to l() function in JavaScript files.

    The source is tokenized (see scan_js), so comments are ignored and quotes,
    apostrophes, '//' or '/*' inside strings do not confuse the extraction.
    """
    strings = {}
    for js_file in js_files:
        try:
            src = js_file.read_text(encoding='utf-8')
            for offset, text in find_l_calls(src):
                if text:
                    _add_location(strings, text, js_file, src, offset)
        except Exception as e:
            print(f"Error reading {js_file}: {e}")
    return strings

def extract_html_strings_from_js(js_files):
    """Extract the text of ds-i18n elements built from HTML inside JavaScript strings.

    Each string literal is checked on its own, and the text is unescaped so the key
    is the runtime value (e.g. 'Don\\'t' → "Don't"). Elements whose text contains a
    ${...} placeholder are dynamic and skipped: l() calls inside them are already
    found by extract_l_function_strings.
    """
    strings = {}
    for js_file in js_files:
        try:
            src = js_file.read_text(encoding='utf-8')
            _, literals = scan_js(src)
            for start, (quote, raw, _end) in literals.items():
                if 'ds-i18n' not in raw:
                    continue
                for match in HTML_I18N_IN_JS.finditer(raw):
                    text = match.group(2)
                    if '${' in text:
                        continue
                    text = unescape_js_string(text)
                    # Skip complex content; allow simple formatting tags only
                    if '<' in re.sub(r'</?(?:b|i|em|strong|span)>', '', text):
                        continue
                    if text:
                        _add_location(strings, text, js_file, src, start + 1 + match.start())
        except Exception as e:
            print(f"Error reading {js_file}: {e}")
    return strings

def load_translation_keys():
    """Load all translation keys from language files.

    Returns:
        tuple: (all_keys, keys_by_language)
            - all_keys: set of all unique keys across all language files
            - keys_by_language: dict mapping language code to set of keys in that language
    """
    all_keys = set()
    keys_by_language = {}

    lang_files = list(LANG_DIR.glob("*.json"))

    if not lang_files:
        print(f"Warning: No language files found in {LANG_DIR}")
        return all_keys, keys_by_language

    # Load keys from all language files
    for lang_file in lang_files:
        try:
            # Extract language code from filename (e.g., "en_us" from "en_us.json")
            lang_code = lang_file.stem

            with open(lang_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                keys = set(data.keys())
                keys.discard("")  # Remove empty string key if present

                keys_by_language[lang_code] = keys
                all_keys.update(keys)
        except Exception as e:
            print(f"Error reading {lang_file}: {e}")

    # Remove empty string key if present
    all_keys.discard("")

    return all_keys, keys_by_language

def analyze(log=None):
    """Scan the source files and language files and compare them.

    Args:
        log: optional callable used to print progress messages (nothing is printed when None)

    Returns:
        dict with the scan results, including:
            - used_strings: set of translatable strings found in code
            - used_strings_with_locations: dict string → list of {file, line, col}
            - excluded_strings: strings skipped as non-translatable
            - translation_keys: set of keys found in the language files (special keys removed)
            - keys_by_language: dict language code → set of keys (special keys removed)
            - missing_translations: strings used in code but absent from the language files
            - missing_by_language: dict string → sorted list of languages missing it
            - unused_translations: keys no longer used in code (whitelist excluded)
    """
    log = log or (lambda *args, **kwargs: None)

    # Find all source files
    log("Scanning source files...")
    html_files = find_html_files()
    js_files = find_js_files()
    log(f"Found {len(html_files)} HTML files")
    log(f"Found {len(js_files)} JavaScript files")
    log()

    # Extract strings from source files
    log("Extracting translation strings from source files...")
    ds_i18n_strings = extract_ds_i18n_strings(html_files)
    l_function_strings = extract_l_function_strings(js_files)
    html_in_js_strings = extract_html_strings_from_js(js_files)
    log(f"Found {len(ds_i18n_strings)} strings with ds-i18n class in HTML files")
    log(f"Found {len(l_function_strings)} strings in l() function calls")
    log(f"Found {len(html_in_js_strings)} strings with ds-i18n class in JavaScript files")
    log()

    # Combine all used strings and filter out excluded patterns
    # Merge the three dictionaries, combining location lists for duplicate strings
    all_used_strings_with_locations = {}
    for source in (ds_i18n_strings, l_function_strings, html_in_js_strings):
        for text, locations in source.items():
            all_used_strings_with_locations.setdefault(text, []).extend(locations)

    excluded_strings = {s for s in all_used_strings_with_locations.keys() if should_exclude_string(s)}
    used_strings_with_locations = {k: v for k, v in all_used_strings_with_locations.items() if k not in excluded_strings}
    used_strings = set(used_strings_with_locations.keys())

    if excluded_strings:
        log(f"Excluded {len(excluded_strings)} non-translatable strings (CSS selectors, etc.)")
        if VERBOSE:
            for s in sorted(excluded_strings):
                log(f"  - \"{s}\"")
        log()

    # Load translation keys
    log("Loading translation keys from language files...")
    translation_keys, keys_by_language = load_translation_keys()
    log(f"Found {len(translation_keys)} keys in translation files")
    log(f"Found {len(keys_by_language)} language files")
    log()

    # Remove special keys from comparison
    translation_keys_for_comparison = translation_keys - SPECIAL_KEYS
    keys_by_language_filtered = {lang_code: keys - SPECIAL_KEYS for lang_code, keys in keys_by_language.items()}

    # Find missing translations: strings used in code that are absent from at least
    # one language file (not only those absent from all of them), with the languages
    # that miss each one
    missing_by_language = {}
    # Whitelisted keys are not found in code, but every language must still have them
    # once at least one language does
    for string in used_strings | (WHITELIST_UNUSED & translation_keys_for_comparison):
        missing_langs = sorted(
            lang_code for lang_code, keys in keys_by_language_filtered.items() if string not in keys
        )
        if missing_langs:
            missing_by_language[string] = missing_langs
    missing_translations = set(missing_by_language)

    # Find unused translations (in translation files but not used in code)
    # Exclude whitelisted strings from unused check
    unused_translations = (translation_keys_for_comparison - used_strings) - WHITELIST_UNUSED

    return {
        "used_strings": used_strings,
        "used_strings_with_locations": used_strings_with_locations,
        "excluded_strings": excluded_strings,
        "translation_keys": translation_keys_for_comparison,
        "keys_by_language": keys_by_language_filtered,
        "missing_translations": missing_translations,
        "missing_by_language": missing_by_language,
        "unused_translations": unused_translations,
    }

def main():
    if not JSON_OUTPUT:
        print("=" * 80)
        print("Translation String Checker")
        print("=" * 80)
        print()

    result = analyze(log=None if JSON_OUTPUT else print)
    used_strings = result["used_strings"]
    used_strings_with_locations = result["used_strings_with_locations"]
    excluded_strings = result["excluded_strings"]
    translation_keys_for_comparison = result["translation_keys"]
    keys_by_language = result["keys_by_language"]
    missing_translations = result["missing_translations"]
    missing_by_language = result["missing_by_language"]
    unused_translations = result["unused_translations"]

    # Output results
    if JSON_OUTPUT:
        # Build missing translations with locations and missing languages
        missing_with_locations = []
        for string in sorted(missing_translations):
            entry = {
                "string": string,
                "missing_from_languages": missing_by_language.get(string, [])
            }
            if string in used_strings_with_locations:
                entry["locations"] = used_strings_with_locations[string]
            missing_with_locations.append(entry)

        result = {
            "summary": {
                "total_strings_used": len(used_strings),
                "total_translation_keys": len(translation_keys_for_comparison),
                "total_languages": len(keys_by_language),
                "missing_count": len(missing_translations),
                "unused_count": len(unused_translations),
                "excluded_count": len(excluded_strings),
                "whitelisted_count": len(WHITELIST_UNUSED)
            },
            "missing_translations": missing_with_locations,
            "unused_translations": sorted(unused_translations),
            "excluded_strings": sorted(excluded_strings),
            "whitelisted_strings": sorted(WHITELIST_UNUSED)
        }
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 1 if (missing_translations or unused_translations) else 0

    # Print results (text format)
    print("=" * 80)
    print("RESULTS")
    print("=" * 80)
    print()

    if missing_translations:
        print(f"⚠️  MISSING TRANSLATIONS ({len(missing_translations)} strings)")
        print("These strings are used in code but missing from one or more translation files:")
        print("-" * 80)
        for string in sorted(missing_translations):
            print(f"  - \"{string}\"")
            # Show first location where this string was found (skip in compact mode)
            if not COMPACT and string in used_strings_with_locations:
                locations = used_strings_with_locations[string]
                if locations:
                    loc = locations[0]
                    print(f"    → {loc['file']}:{loc['line']}:{loc['col']}")
                    if len(locations) > 1:
                        print(f"    (and {len(locations) - 1} more location{'s' if len(locations) > 2 else ''})")
            # Show which languages are missing this translation (skip in compact mode)
            if not COMPACT and string in missing_by_language:
                missing_langs = missing_by_language[string]
                if len(missing_langs) == len(keys_by_language):
                    print(f"    Missing from: ALL languages ({len(missing_langs)})")
                else:
                    # Show first few languages, then count
                    if len(missing_langs) <= 5:
                        print(f"    Missing from: {', '.join(missing_langs)}")
                    else:
                        print(f"    Missing from: {', '.join(missing_langs[:5])} (and {len(missing_langs) - 5} more)")
        print()
    else:
        print("✅ No missing translations found!")
        print()

    if unused_translations:
        print(f"ℹ️  UNUSED TRANSLATIONS ({len(unused_translations)} strings)")
        print("These strings are in translation files but not used in code:")
        print("-" * 80)
        for string in sorted(unused_translations):
            print(f"  - \"{string}\"")
        print()
    else:
        print("✅ No unused translations found!")
        print()

    # Summary
    print("=" * 80)
    print("SUMMARY")
    print("=" * 80)
    print(f"Total strings used in code: {len(used_strings)}")
    print(f"Total keys in translation files: {len(translation_keys_for_comparison)}")
    print(f"Missing translations: {len(missing_translations)}")
    print(f"Unused translations: {len(unused_translations)}")
    print(f"Whitelisted strings: {len(WHITELIST_UNUSED)}")
    print()

    if missing_translations or unused_translations:
        print("⚠️  Translation files need updates!")
        return 1
    else:
        print("✅ All translations are in sync!")
        return 0

if __name__ == "__main__":
    exit(main())
