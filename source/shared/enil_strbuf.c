/* ============================================================================
 * Growable byte buffer + HTML/JS/URL escaping; see enil_strbuf.h. One copy of
 * the machinery the HTML renderer and message formatter both need.
 * ==========================================================================*/

#include "enil_strbuf.h"
#include <stdlib.h>
#include <string.h>
#include <stdio.h>

int esb_init(ENILStrBuf *b) {
  if (!b) return 0;
  b->buf = (char *)malloc(1024);
  b->len = 0;
  b->cap = b->buf ? 1024 : 0;
  if (b->buf) b->buf[0] = '\0';
  return b->buf != NULL;
}

static int esb_grow(ENILStrBuf *b, size_t need) {
  size_t ncap;
  char *nb;
  if (!b || !b->buf) return 0;
  if (b->len + need < b->cap) return 1;
  ncap = b->cap ? b->cap * 2 : 1024;
  while (ncap <= b->len + need) ncap *= 2;
  nb = (char *)realloc(b->buf, ncap);
  if (!nb) return 0;
  b->buf = nb;
  b->cap = ncap;
  return 1;
}

void esb_append(ENILStrBuf *b, const char *s, size_t n) {
  if (!s || !esb_grow(b, n + 1)) return;
  memcpy(b->buf + b->len, s, n);
  b->len += n;
  b->buf[b->len] = '\0';
}

void esb_append_str(ENILStrBuf *b, const char *s) {
  if (s) esb_append(b, s, strlen(s));
}

void esb_int(ENILStrBuf *b, int v) {
  char t[16];
  int n = snprintf(t, sizeof(t), "%d", v);
  if (n > 0) esb_append(b, t, (size_t)n);
}

/* ----------------------------------------------------------------------------
 * Glyph safety (Legacy WebKit1 tier only; off by default, see enil_strbuf.h).
 * A process-wide flag because the escapers are the single funnel every chat
 * page's text goes through — the UI layer flips it once at launch (via
 * [ENILAccount setGlyphSafetyEnabled:], main thread, before any worker/SSE
 * thread exists) instead of threading a mode through every esb_html* call
 * site. Both consumers of the policy live here: esb_html_core() for markup and
 * esb_glyph_sanitize() for the JS push paths; both ask esb_glyph_policy().
 * ==========================================================================*/
static int g_esb_glyph_safety = 0;

void esb_set_glyph_safety(int enabled) { g_esb_glyph_safety = enabled ? 1 : 0; }
int  esb_glyph_safety_enabled(void) { return g_esb_glyph_safety; }

/* U+FFFD REPLACEMENT CHARACTER, pre-encoded. */
#define ESB_REPLACEMENT "\xEF\xBF\xBD"

/* Strict, non-recursive UTF-8 scalar decoder. Returns the byte length of a
 * complete, well-formed (shortest-form, no surrogate, <= U+10FFFF) sequence
 * at p — which is guaranteed to fit in n bytes — and stores the scalar in
 * *cp. Returns 0 when the bytes at p cannot start one or the sequence is
 * truncated by the end of the input; callers copy such bytes verbatim rather
 * than guessing, which is exactly what the plain byte loop does today. */
static size_t esb_utf8_decode(const unsigned char *p, size_t n, unsigned long *cp) {
  unsigned long lead = p[0], lo2, hi2, v;
  size_t len, i;
  if (lead < 0x80) { *cp = lead; return 1; }
  if (lead >= 0xC2 && lead <= 0xDF) {
    len = 2; v = lead & 0x1F; lo2 = 0x80; hi2 = 0xBF;
  } else if (lead >= 0xE0 && lead <= 0xEF) {
    /* E0 must not be overlong, ED must not encode a surrogate. */
    len = 3; v = lead & 0x0F;
    lo2 = (lead == 0xE0) ? 0xA0 : 0x80;
    hi2 = (lead == 0xED) ? 0x9F : 0xBF;
  } else if (lead >= 0xF0 && lead <= 0xF4) {
    /* F0 must not be overlong, F4 must not exceed U+10FFFF. */
    len = 4; v = lead & 0x07;
    lo2 = (lead == 0xF0) ? 0x90 : 0x80;
    hi2 = (lead == 0xF4) ? 0x8F : 0xBF;
  } else {
    return 0;                            /* stray continuation byte or F5..FF */
  }
  if (n < len) return 0;                 /* sequence runs past the end */
  if (p[1] < lo2 || p[1] > hi2) return 0;
  for (i = 2; i < len; i++)
    if (p[i] < 0x80 || p[i] > 0xBF) return 0;
  for (i = 1; i < len; i++) v = (v << 6) | (unsigned long)(p[i] & 0x3F);
  *cp = v;
  return len;
}

/* The one glyph policy, expressed per scalar. Every consumer below — the HTML
 * escaper and esb_glyph_sanitize() — asks this function and nothing else, so
 * the two can never drift. Returns what to do with a decoded scalar:
 *
 *   ESB_GLYPH_KEEP    leave the bytes alone (all ordinary BMP text);
 *   ESB_GLYPH_DROP    consume the bytes, emit nothing — cluster-forcing marks;
 *   ESB_GLYPH_REPLACE emit U+FFFD in place of the scalar.
 *
 * DROP covers the marks that force ClusterMatching: a fallback font has to
 * cover the base and the selector together, and on the Legacy tier nothing in
 * the cascade does — so CoreText retries the same run forever. Dropping them
 * leaves the base glyph to fall back on its own, which always terminates.
 *
 * REPLACE covers the scalars whose only claimant is LastResort.ttf —
 * everything above the BMP plus the BMP private-use area. libFontParser on
 * that OS cannot build that face's format-13 Unicode cmap, so asking for one
 * throws inside the glyph encoder instead of yielding a box. This is a
 * deliberate approximation: real glyph-coverage queries need CoreText and this
 * is portable C, so a machine that could in fact render a given astral scalar
 * (U+1D11E MUSICAL SYMBOL G CLEF, CJK Extension B with a coverage-bearing
 * Hiragino) still gets U+FFFD. A box instead of a crash is the intended trade.
 */
#define ESB_GLYPH_KEEP    0
#define ESB_GLYPH_DROP    1
#define ESB_GLYPH_REPLACE 2

static int esb_glyph_policy(unsigned long cp) {
  if (cp >= 0xFE00 && cp <= 0xFE0F) return ESB_GLYPH_DROP;   /* VS 1..16 */
  if (cp >= 0xE0100 && cp <= 0xE01EF) return ESB_GLYPH_DROP; /* VS supp. */
  if (cp == 0x20E3 || cp == 0x200D) return ESB_GLYPH_DROP;   /* keycap, ZWJ */
  if (cp > 0xFFFF || (cp >= 0xE000 && cp <= 0xF8FF)) return ESB_GLYPH_REPLACE;
  return ESB_GLYPH_KEEP;
}

/* Glyph-safe HTML pass: the same escapes as the byte loop, applied to decoded
 * scalars, with the policy above. Runs of untouched bytes are copied in one
 * append, exactly like the byte loop, so output for plain text is identical. A
 * malformed byte is left in the run and copied verbatim, so no partial
 * multi-byte sequence is ever emitted or split. */
static void esb_html_core_glyph(ENILStrBuf *b, const unsigned char *s,
                                size_t n, int br) {
  size_t i, run = 0;
  for (i = 0; i < n; ) {
    const char *e = NULL;
    size_t el = 0, len;
    unsigned long cp = 0;
    len = esb_utf8_decode(s + i, n - i, &cp);
    if (len == 0) { i++; continue; }     /* invalid: stays in the verbatim run */
    if (cp < 0x80) {
      switch ((char)cp) {
        case '&': e = "&amp;";  el = 5; break;
        case '<': e = "&lt;";   el = 4; break;
        case '>': e = "&gt;";   el = 4; break;
        case '"': e = "&quot;"; el = 6; break;
        case '\n': if (br) { e = "<br>"; el = 4; } break;
      }
      if (!e) { i += len; continue; }    /* plain ASCII joins the run */
    } else {
      int act = esb_glyph_policy(cp);
      if (act == ESB_GLYPH_KEEP) { i += len; continue; }
      if (act == ESB_GLYPH_DROP) {
        if (i > run) esb_append(b, (const char *)s + run, i - run);
        run = i + len;                   /* consumed, nothing emitted */
        i += len;
        continue;
      }
      e = ESB_REPLACEMENT; el = 3;
    }
    if (i > run) esb_append(b, (const char *)s + run, i - run);
    esb_append(b, e, el);
    run = i + len;
    i += len;
  }
  if (n > run) esb_append(b, (const char *)s + run, n - run);
}

/* The policy on its own, with no HTML escaping — see enil_strbuf.h. Same
 * decoder, same esb_glyph_policy(), same verbatim handling of malformed bytes
 * as the HTML pass; only the escape table is absent, because the caller's
 * output goes to a JS string rather than to markup. With the policy off the
 * input is copied unchanged, which is what keeps iOS byte-identical. */
void esb_glyph_sanitize(ENILStrBuf *out, const char *s) {
  const unsigned char *p;
  size_t n, i, run;
  if (!out || !s) return;
  if (!g_esb_glyph_safety) { esb_append_str(out, s); return; }
  p = (const unsigned char *)s;
  n = strlen(s);
  run = 0;
  for (i = 0; i < n; ) {
    unsigned long cp = 0;
    size_t len = esb_utf8_decode(p + i, n - i, &cp);
    int act;
    if (len == 0) { i++; continue; }     /* invalid: stays in the verbatim run */
    act = esb_glyph_policy(cp);
    if (act == ESB_GLYPH_KEEP) { i += len; continue; }
    if (i > run) esb_append(out, (const char *)p + run, i - run);
    if (act == ESB_GLYPH_REPLACE) esb_append(out, ESB_REPLACEMENT, 3);
    run = i + len;
    i += len;
  }
  if (n > run) esb_append(out, (const char *)p + run, n - run);
}

/* Single-pass HTML escape over n bytes: copies runs of plain chars, expands
 * special chars. When `br` is set, '\n' becomes "<br>" (display text); when
 * clear, newlines pass through (script/attribute context). With glyph safety
 * enabled the same pass runs code point by code point; see above. */
static void esb_html_core(ENILStrBuf *b, const char *s, size_t n, int br) {
  size_t i, run = 0;
  if (!s || n == 0) return;
  if (g_esb_glyph_safety) {
    esb_html_core_glyph(b, (const unsigned char *)s, n, br);
    return;
  }
  for (i = 0; i < n; i++) {
    const char *e = NULL;
    size_t el = 0;
    switch (s[i]) {
      case '&': e = "&amp;";  el = 5; break;
      case '<': e = "&lt;";   el = 4; break;
      case '>': e = "&gt;";   el = 4; break;
      case '"': e = "&quot;"; el = 6; break;
      case '\n': if (br) { e = "<br>"; el = 4; } break;
    }
    if (e) {
      if (i > run) esb_append(b, s + run, i - run);
      esb_append(b, e, el);
      run = i + 1;
    }
  }
  if (n > run) esb_append(b, s + run, n - run);
}

void esb_html(ENILStrBuf *b, const char *s) {
  if (s) esb_html_core(b, s, strlen(s), 0);
}

void esb_html_n(ENILStrBuf *b, const char *s, size_t n) {
  esb_html_core(b, s, n, 0);
}

void esb_html_br(ENILStrBuf *b, const char *s) {
  if (s) esb_html_core(b, s, strlen(s), 1);
}

void esb_html_br_n(ENILStrBuf *b, const char *s, size_t n) {
  esb_html_core(b, s, n, 1);
}

/* Single-pass JS string escape (no surrounding quotes). */
void esb_js(ENILStrBuf *b, const char *s) {
  const char *run;
  if (!s || !*s) return;
  run = s;
  for (; *s; s++) {
    const char *e = NULL;
    size_t el = 0;
    switch (*s) {
      case '\\': e = "\\\\"; el = 2; break;
      case '"':  e = "\\\""; el = 2; break;
      case '\n': e = "\\n";  el = 2; break;
      case '\r': e = "\\r";  el = 2; break;
    }
    if (e) {
      if (s > run) esb_append(b, run, (size_t)(s - run));
      esb_append(b, e, el);
      run = s + 1;
    }
  }
  if (s > run) esb_append(b, run, (size_t)(s - run));
}

static int is_url_unreserved(unsigned char c) {
  if (c >= 'A' && c <= 'Z') return 1;
  if (c >= 'a' && c <= 'z') return 1;
  if (c >= '0' && c <= '9') return 1;
  return c == '-' || c == '_' || c == '.' || c == '~';
}

/* Percent-encode. When `keep_slash` is set, '/' is treated as safe so a
 * filesystem path used in a file:// URL stays traversable. */
static void esb_url_core(ENILStrBuf *b, const char *s, int keep_slash) {
  static const char hex[] = "0123456789ABCDEF";
  const unsigned char *p = (const unsigned char *)s;
  char enc[3];
  if (!s) return;
  enc[0] = '%';
  for (; *p; p++) {
    if (is_url_unreserved(*p) || (keep_slash && *p == '/')) {
      esb_append(b, (const char *)p, 1);
    } else {
      enc[1] = hex[*p >> 4];
      enc[2] = hex[*p & 15];
      esb_append(b, enc, 3);
    }
  }
}

void esb_url(ENILStrBuf *b, const char *s) {
  esb_url_core(b, s, 0);
}

void esb_url_path(ENILStrBuf *b, const char *s) {
  esb_url_core(b, s, 1);
}
