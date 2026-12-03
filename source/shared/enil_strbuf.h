#ifndef ENIL_STRBUF_H
#define ENIL_STRBUF_H

#include <stddef.h>

/* ============================================================================
 * Growable byte buffer + HTML/JS/URL escaping helpers shared by the HTML page
 * renderer (enil_html.c) and the message-body formatter (enil_message_format.c).
 * Both previously carried byte-for-byte copies of this machinery; the only
 * behavioural difference was newline handling during HTML escape, which is now
 * expressed by the two entry points esb_html (leaves '\n' alone) and
 * esb_html_br ('\n' -> "<br>"). All appenders are no-ops on a failed/empty
 * buffer or NULL input, so call sites need not check after esb_init.
 * ==========================================================================*/
typedef struct { char *buf; size_t len, cap; } ENILStrBuf;

/* Allocate the backing store. Returns 1 on success, 0 on alloc failure
 * (in which case every appender below is a safe no-op). */
int  esb_init(ENILStrBuf *b);

/* Append n raw bytes / a NUL-terminated string verbatim (no escaping). */
void esb_append(ENILStrBuf *b, const char *s, size_t n);
void esb_append_str(ENILStrBuf *b, const char *s);

/* Append a decimal int. */
void esb_int(ENILStrBuf *b, int v);

/* HTML-escape (&, <, >, "): esb_html* leave newlines, esb_html_br* map
 * '\n' to "<br>". The _n forms process exactly n bytes; the others strlen.
 * When glyph safety is on (see below) the same escapes still apply; only the
 * additional glyph policy is layered on top. */
void esb_html(ENILStrBuf *b, const char *s);
void esb_html_n(ENILStrBuf *b, const char *s, size_t n);
void esb_html_br(ENILStrBuf *b, const char *s);
void esb_html_br_n(ENILStrBuf *b, const char *s, size_t n);

/* Glyph-safety policy for the renderer — the esb_html* escapers below and
 * esb_glyph_sanitize() at the end of this block. Default OFF, which keeps every
 * esb_html* / esb_html_br* output byte-identical to before. The macOS UI layer
 * turns it on when it is about to typeset through the Legacy WebKit1 tier,
 * whose CoreText glyph encoder does not terminate on a cluster no font in the
 * cascade can cover (unbounded AppendUnmappedCharRun recursion -> main-thread
 * stack exhaustion).
 *
 * With the policy on, esb_html* decode UTF-8 scalars and, after the normal
 * escapes:
 *   - drop U+FE00..U+FE0F and U+E0100..U+E01EF (variation selectors),
 *     U+20E3 (combining enclosing keycap) and U+200D (ZWJ), which force
 *     ClusterMatching requirements a single font cannot satisfy; and
 *   - replace every non-BMP scalar (cp > 0xFFFF) and the BMP private-use
 *     range U+E000..U+F8FF with U+FFFD, because the only face on that OS
 *     claiming them is LastResort.ttf, whose format-13 Unicode cmap
 *     libFontParser cannot build.
 * ASCII and all other BMP text pass through untouched, and malformed UTF-8 is
 * copied byte-for-byte exactly as before.
 *
 * Call from the main thread before any worker/SSE thread is created; never
 * toggle at runtime. The flag is process-wide and read by every escaper call,
 * including the ones made from the SSE reader pthread and while DB rows are
 * loaded (enil_sync.c, enil_account.c) — so flipping it while those threads run
 * is a data race: the compiler does not even have to reorder the store for a
 * reader to straddle the change and emit a page that mixes both policies.
 * UI code arms it through [ENILAccount setGlyphSafetyEnabled:] rather than
 * importing this header (AGENTS.md, C/Objective-C boundary). */
void esb_set_glyph_safety(int enabled);

/* Diagnostic/test accessor for the flag above. Not for production branching:
 * the only supported readers are the offline harness (native_glyph_safety.c)
 * and whatever the UI wants to log about its own call. */
int  esb_glyph_safety_enabled(void);

/* Apply exactly the glyph policy described above — same decoder, same dropped
 * and replaced scalars — WITHOUT HTML escaping, appending the result to `out`.
 * For text destined for a JS string argument (esb_js -> createTextNode), which
 * must not be HTML-escaped: the incremental push paths that do not go through
 * esb_html* need this to stay policy-identical to the page-load render. A
 * no-op copy when the policy is off. `out` must already be esb_init'ed. */
void esb_glyph_sanitize(ENILStrBuf *out, const char *s);

/* JS string escape (\\, ", \n, \r): no surrounding quotes. */
void esb_js(ENILStrBuf *b, const char *s);

/* RFC 3986 percent-encode. esb_url keeps only unreserved chars; esb_url_path
 * additionally keeps '/' so file:// paths stay traversable. */
void esb_url(ENILStrBuf *b, const char *s);
void esb_url_path(ENILStrBuf *b, const char *s);

/* Append a string literal without a strlen call. */
#define ESB_LIT(b, s) esb_append((b), (s), sizeof(s) - 1)

#endif
