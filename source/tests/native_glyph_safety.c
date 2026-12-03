/* Offline driver for the Legacy-tier glyph-safety policy in enil_strbuf.c.
 *
 * Reads a case count and the NUL-terminated input cases from stdin
 * ("<count>\n" followed by exactly that many records) and writes one
 * NUL-terminated result per case:
 *
 *   mode 0 / 1     four results per case, in the order
 *                  esb_html_n, esb_html, esb_html_br_n, esb_html_br
 *   mode cmp0/1    three results per case: esb_glyph_sanitize, esb_html_n,
 *                  esb_html_br_n — what the Python suite needs to prove the
 *                  JS-string helper and the HTML escaper apply one policy
 *   mode rm0/1     one result per case: the setReadMarkerForReader(...) JS
 *                  enil_html_js_set_read_marker_for_reader() builds with the
 *                  case as the group member's display name (Major 2's path)
 *   mode page0/1   one result per case: the complete chat page the production
 *                  renderer (enil_html.c) builds from that one message body
 *
 * The mode suffix is handed to esb_set_glyph_safety() before anything is
 * rendered, so the driver compares the disabled and enabled passes with the
 * same inputs. Inputs may contain arbitrary bytes (invalid UTF-8 included);
 * only NUL is a delimiter, so no case may embed one — that is a limit of this
 * framing, not a property of the escapers, which copy whatever bytes esb_html_n
 * is handed (esb_js likewise emits no escape for a NUL it is given). The
 * assertions below therefore check the buffer invariants for the inputs the
 * suite actually supplies, and nothing more.
 *
 * The invariants that cannot be checked from the bytes themselves — the buffer
 * stays NUL-terminated and holds no embedded NUL — are asserted here.
 * test_native_glyph_safety.py does the rest. */
#include "enil_strbuf.h"
#include "enil_html.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* enil_html.c formats timestamps through the engine layer; the layout test
 * stubs it the same way (see native_chat_layout.c). Dates are irrelevant to
 * the glyph policy, and every case uses the same timestamp. */
int enil_format_date_string(long long ms, char *out, size_t size) {
  (void)ms; (void)out; (void)size; return -1;
}

/* One escaped result: asserts the buffer invariants, then writes it out. */
static void emit(ENILStrBuf *b) {
  assert(b->buf != NULL);
  assert(b->buf[b->len] == '\0');
  assert(strlen(b->buf) == b->len);   /* no embedded NUL was ever emitted */
  if (b->len && fwrite(b->buf, 1, b->len, stdout) != b->len) exit(2);
  if (putc('\0', stdout) == EOF) exit(2);
  free(b->buf);
}

static void escape_all(const char *in, size_t n) {
  ENILStrBuf b;
  esb_init(&b); esb_html_n(&b, in, n); emit(&b);
  esb_init(&b); esb_html(&b, in);      emit(&b);
  esb_init(&b); esb_html_br_n(&b, in, n); emit(&b);
  esb_init(&b); esb_html_br(&b, in);   emit(&b);
}

/* esb_glyph_sanitize() plus both HTML flavours for one case: the suite checks
 * that the two agree on the policy for every input, i.e. that the JS-string
 * helper can never drift from what esb_html_core_glyph() does. */
static void compare_policy(const char *in, size_t n) {
  ENILStrBuf b;
  char *nul = (char *)malloc(n + 1);
  if (!nul) exit(2);
  memcpy(nul, in, n);
  nul[n] = '\0';
  esb_init(&b); esb_glyph_sanitize(&b, nul); emit(&b);
  esb_init(&b); esb_html_n(&b, in, n);       emit(&b);
  esb_init(&b); esb_html_br_n(&b, in, n);    emit(&b);
  free(nul);
}

/* The Major-2 path: the group read-receipt label whose text the page JS puts in
 * the DOM with createTextNode(), bypassing esb_html entirely. */
static void render_read_marker_js(const char *in, size_t n) {
  char *nul = (char *)malloc(n + 1);
  char *js;
  if (!nul) exit(2);
  memcpy(nul, in, n);
  nul[n] = '\0';
  js = enil_html_js_set_read_marker_for_reader("u_glyphprobe0", nul, "m1");
  assert(js);
  {
    ENILStrBuf b;
    esb_init(&b);
    esb_append_str(&b, js);
    emit(&b);
  }
  enil_html_free(js);
  free(nul);
}

/* One message body through the real page renderer, so the assertions cover
 * the whole chat-page path (enil_html.c -> esb_html*), not just the escaper. */
static void render_page(const char *in, size_t n) {
  char *text = (char *)malloc(n + 1);
  ENILHTMLMessage msg;
  char *page;
  memset(&msg, 0, sizeof(msg));
  memcpy(text, in, n);
  text[n] = '\0';
  msg.message_id = "m1";
  msg.sender_name = "ディプント代々木店";
  msg.text = text;
  msg.created_at = 1700000000000LL;
  page = enil_html_page_with_css_more(&msg, 1, "", "", 0, 0, NULL, 0, NULL);
  assert(page);
  {
    ENILStrBuf b;
    esb_init(&b);
    esb_append_str(&b, page);
    emit(&b);
  }
  enil_html_free(page);
  free(text);
}

int main(int argc, char **argv) {
  enum { MODE_ESCAPE, MODE_PAGE, MODE_POLICY, MODE_MARKER } mode_id = MODE_ESCAPE;
  char *data = NULL;
  size_t cap = 0, len = 0, pos = 0, nl = 0, mlen = 0;
  long wanted, produced;
  const char *mode = NULL;
  int on;

  /* "<prefix><0|1>": the suffix is the esb_set_glyph_safety() mode, the prefix
   * picks what the case is rendered through (see the header comment for how
   * many fields each mode emits per case — the Python suite asserts them). */
  if (argc == 2) {
    mode = argv[1];
    mlen = strlen(mode);
    if (mlen == 1 && (mode[0] == '0' || mode[0] == '1')) mode_id = MODE_ESCAPE;
    else if (mlen == 5 && strncmp(mode, "page", 4) == 0) mode_id = MODE_PAGE;
    else if (mlen == 4 && strncmp(mode, "cmp", 3) == 0) mode_id = MODE_POLICY;
    else if (mlen == 3 && strncmp(mode, "rm", 2) == 0) mode_id = MODE_MARKER;
    else mode = NULL;
  }
  if (!mode || (mode[mlen - 1] != '0' && mode[mlen - 1] != '1')) {
    fprintf(stderr, "usage: %s <0|1|page0|page1|cmp0|cmp1|rm0|rm1> "
                    "< '<count>\\n' + NUL-terminated cases\n", argv[0]);
    return 1;
  }
  on = mode[mlen - 1] == '1';
  esb_set_glyph_safety(on);
  assert(esb_glyph_safety_enabled() == on);
  setvbuf(stdout, NULL, _IOFBF, 1u << 16);

  /* Slurp stdin; the harness inputs are test fixtures, not streams. */
  for (;;) {
    char tmp[8192];
    size_t got = fread(tmp, 1, sizeof(tmp), stdin);
    if (got == 0) break;
    if (len + got + 1 > cap) {
      char *grown;
      cap = (len + got + 1) * 2;
      grown = (char *)realloc(data, cap);
      if (!grown) return 2;
      data = grown;
    }
    memcpy(data + len, tmp, got);
    len += got;
  }
  if (ferror(stdin)) return 2;

  /* "<count>\n" then exactly `count` NUL-terminated records, so an empty
   * case is an empty record and the count removes any ambiguity about a
   * trailing delimiter. */
  for (nl = 0; nl < len && data[nl] != '\n'; nl++) {}
  if (nl == len) { fprintf(stderr, "missing case-count newline\n"); return 1; }
  data[nl] = '\0';
  wanted = strtol(data, NULL, 10);
  if (wanted < 0) return 1;

  pos = nl + 1;
  for (produced = 0; produced < wanted; produced++) {
    size_t start = pos, end = pos;
    while (end < len && data[end] != '\0') end++;
    if (end == len) { fprintf(stderr, "case %ld of %ld truncated\n",
                              produced, wanted); return 1; }
    switch (mode_id) {
      case MODE_PAGE:   render_page(data + start, end - start); break;
      case MODE_POLICY: compare_policy(data + start, end - start); break;
      case MODE_MARKER: render_read_marker_js(data + start, end - start); break;
      default:          escape_all(data + start, end - start); break;
    }
    pos = end + 1;
  }
  free(data);
  return fflush(stdout) == 0 ? 0 : 2;
}
