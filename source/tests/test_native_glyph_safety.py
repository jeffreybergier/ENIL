"""Linux-only Legacy-tier glyph safety in the shared HTML escaper.

Compiles production C (source/shared/enil_strbuf.c plus the page renderer in
source/shared/enil_html.c) with the flags the native suites use and drives it
through native_glyph_safety.c, which reports, for every input case and in both
glyph-safety modes:

  * esb_html_n / esb_html / esb_html_br_n / esb_html_br output,
  * esb_glyph_sanitize() output next to both escapers, so the JS-string helper
    and the HTML escaper are proven to apply one and the same policy,
  * the setReadMarkerForReader(...) JS built by
    enil_html_js_set_read_marker_for_reader() — the group read-receipt label,
    which reaches the DOM through createTextNode() and so through no escaper
    at all,
  * and the complete chat page the renderer builds from one message body.

Context: on the Legacy WebKit1 tier (OS X 10.9) CoreText's glyph encoder does
not terminate on a grapheme cluster that no font in the cascade covers —
TGlyphEncoder::AppendUnmappedCharRun recurses into
RunUnicodeEncoderRecursively for the same CFRange until the 8 MB main stack is
exhausted and the process dies on the guard page. ENIL cannot fix CoreText, so
it removes the input characters that drive the loop — but only when that tier
is in use, which is why the policy is off by default and iOS never sees it.
"""
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[2]

REPLACEMENT = '\ufffd'

# Cluster-forcing marks the policy deletes, and the scalars it turns into
# U+FFFD because LastResort.ttf is their only claimant on that machine.
DROPPED = frozenset([chr(c) for c in range(0xFE00, 0xFE10)] +
                    [chr(c) for c in range(0xE0100, 0xE01F0)] +
                    ['\u20e3', '\u200d'])

# The two sequences that reproduced the crash, verbatim from the tail of the
# repeated promo message in chat ub273b34f194fc5f74d6e311eeca17b77. U+1F929
# has zero matching fonts on that machine; U+260E+U+FE0E is the only VS15
# sequence in the whole database (every other page uses VS16 alone).
CRASH_TAIL_1 = 'ご来店お待ちしてます\U0001f929'
CRASH_TAIL_2 = 'ディプント代々木店\n\u260e\ufe0e03-6276-7821'

# The crashing chat's rendered-page character inventory: the 214 distinct code
# points of the <div class="enil-text"> bodies of
# evidence/chats_all/ub273b34f194fc5f74d6e311eeca17b77.html, each kept once at
# its first occurrence. Deduplicated so the fixture stays small; that means it
# is compared code point by code point, not as running text (CRASH_TAIL_*
# above cover contiguous real strings).
CRASH_PAGE_CODEPOINTS = (
    '\u3053\u3093\u306b\u3061\u30ef\u30a4\u30f3\U0001f377\n'
    '\u30c7\u30a3\u30d7\u30c8\u4ee3\u3005\u6728\u5e97\u3067\u3059'
    '\u2757\ufe0f'
    '\u4eca\u5468\u306e\u30af\u30fc\u30dd\u3092\u914d\u4fe1\u3055'
    '\u308c\u3066\u9802\u304d\u307e\u305b\u203c\ufe0f'
    '\u7686\u69d8\u3054\u6765\u5e97\u304a\u5f85\u3057\u308a'
    '\u263a\ufe0f\u23f0\u55b6\u696d\u6642\u9593\u6708\u311c\u6728 '
    '17:0-\u7fcc3\u91d14\u571f\u3001\u65e5(\u795d\u524d)6\u30002.'
    '\u5f97\u306a\u60c5\u5831\u20e3\U0001f33c'
    '\u30cf\u30c3\u30d4\u30a2\u30ef\u30fc\u6bcf\u958b\u50ac\u4e2d'
    '\u219398\u2026LINE\u4f1a\u54e1\u9650\u5b9a\u770b\u677f\u5546'
    '\u54c1\u300e\u30e9\u30d6\u30eb\u30b9\u30b3\u30dc\u4f55\u672c'
    '\u98f2\u3082%\u30aa\u30d5\u300f\u2728\xa5,'
    '\u2192\uff08\u7a0e\u8fbc\uff09/\u7e70\u8fd4\u5fa1\u5229\u7528'
    '\u3051\U0001f604\u671f\u5185\u305f\u3089\U0001f495'
    '\u203b\u753b\u9762\u63d0\u793a\u304f\u3060\u3044\u3002\u306f'
    '\u305d\u4ed6\u30b5\u30d3\u30c8\u4f75\u4e0d\u53ef\u4e7e\u676f'
    '\uff01\U0001f929\u260e\ufe0e\u30b7\u30d0\u30a6\u5e03\u4f11'
    '\u534a\u98455\u706b\u6c34W\u3088\u65b0\u30e1\u30cb\u30e5\u30bf'
    '\u7a2e\u985e\u4f7f\u8d64\u30d9\u30b0\u30ea\U0001f34e'
    '\u5927\u4eba\u6c17\u751f\u30e0\u30df\u76db\u30de\u79cb\u304c'
    '\u5ea7\u3070\u89e3\u7981\u30b8\u30e7\u30ec\u30cc\u5e74\u610f'
    '\u30c9\u4f5c\u3063\u307f\u3084'
)


# Both sides of every range the policy acts on. Each entry is (code point,
# 'keep' | 'drop' | 'replace'); POLICY_BOUNDARY_KEEP is the pass-through half,
# which must survive byte-for-byte so widening a range by one fails loudly.
# U+E00FF and U+E01F0 sit outside the variation selectors but above the BMP, so
# they are replaced rather than dropped — deleting them (an off-by-one on
# U+E0100/U+E01EF) is a different answer and fails the same way.
POLICY_BOUNDARY = (
    (0x200B, 'keep'),        # ZERO WIDTH SPACE, next to ZWJ
    (0x200C, 'keep'),        # ZERO WIDTH NON-JOINER, next to ZWJ
    (0x200D, 'drop'),        # ZWJ
    (0x200E, 'keep'),        # LEFT-TO-RIGHT MARK, next to ZWJ
    (0x20E2, 'keep'),        # COMBINING ENCLOSING SCREEN, next to the keycap
    (0x20E3, 'drop'),        # COMBINING ENCLOSING KEYCAP
    (0x20E4, 'keep'),        # COMBINING ENCLOSING UPWARD POINTING TRIANGLE
    (0xD7FF, 'keep'),        # last scalar before the private-use area
    (0xE000, 'replace'),     # first BMP private-use scalar
    (0xF8FF, 'replace'),     # last BMP private-use scalar
    (0xF900, 'keep'),        # CJK COMPATIBILITY IDEOGRAPH first
    (0xFDFF, 'keep'),        # ARABIC LIGATURE AZZA WA JALL, just below VS1
    (0xFE00, 'drop'),        # VARIATION SELECTOR-1
    (0xFE0F, 'drop'),        # VARIATION SELECTOR-16
    (0xFE10, 'keep'),        # just above VS16 (a vertical presentation form)
    (0xFFFF, 'keep'),        # last BMP scalar
    (0x10000, 'replace'),    # first astral scalar
    (0xE00FF, 'replace'),    # unassigned, just below the supplementary VSs
    (0xE0100, 'drop'),       # VARIATION SELECTOR-17
    (0xE01EF, 'drop'),       # VARIATION SELECTOR-256
    (0xE01F0, 'replace'),    # unassigned, just above the supplementary VSs
    (0x10FFFF, 'replace'),   # last Unicode scalar
)
POLICY_BOUNDARY_KEEP = tuple(cp for cp, act in POLICY_BOUNDARY if act == 'keep')

# Display names a group read-receipt can carry (the Major-2 path): the crash
# scalars, the VS15 sequence, a ZWJ family cluster, a keycap, PUA, and the
# supplementary variation selectors, each mixed with ordinary BMP text.
GROUP_RECEIPT_NAMES = (
    '\U0001f929',
    '\u260e\ufe0e',
    '\u2764\ufe0f',
    'A\U0001f468\u200d\U0001f469B',
    '1\ufe0f\u20e3',
    'P\u30c7\ue000',
    'v\U000e0100',
    '\u30c7\u3042a',
)

# Inputs for the esb_glyph_sanitize()/esb_html policy-equivalence test.
POLICY_EQUIV_CASES = (
    '', 'plain', '<&>"', 'a & b\nc', '\u30c7',
    '\U0001f929', '\u260e\ufe0e', '\u2764\ufe0f',
    '1\ufe0f\u20e3', 'A\U0001f468\u200d\U0001f469B',
    '\ue000\uf8ff\U000e0100', CRASH_TAIL_1, CRASH_TAIL_2,
    CRASH_PAGE_CODEPOINTS,
)

# Every BMP scalar (NUL and the surrogates aside) plus astral samples and the
# whole supplementary-variation-selector neighbourhood: one string, so the
# equivalence test sweeps ~65k scalars per run rather than a handful.
POLICY_SWEEP = (''.join(chr(cp) for cp in range(0x0001, 0xD800)) +
                ''.join(chr(cp) for cp in range(0xE000, 0x10000)) +
                ''.join(chr(cp) for cp in range(0x10000, 0x110000, 0x2711)) +
                ''.join(chr(cp) for cp in range(0xE00F0, 0xE0200)) +
                '\U0001d11e\U00020000\U000f0000\U0010fffd\U0010ffff')


def html_escape(data: bytes, br: bool) -> bytes:
    """The same byte loop as legacy_html_escape(), used as a pure function of
    intermediate bytes rather than as a description of the old escaper.
    `html_escape(esb_glyph_sanitize(x), br) == esb_html(x)` is the exact
    relationship between the policy helper and the escaper — the escaping is
    orthogonal to the glyph policy because it only ever touches ASCII."""
    return legacy_html_escape(data, br)


def legacy_html_escape(data: bytes, br: bool) -> bytes:
    """Reference copy of esb_html_core() as written before glyph safety
    existed: one byte loop over '&', '<', '>', '"' (plus '\n' when `br`).
    The disabled path has to stay byte-for-byte equal to this."""
    out = []
    for i in range(len(data)):
        c = data[i:i + 1]
        if c == b'&':
            out.append(b'&amp;')
        elif c == b'<':
            out.append(b'&lt;')
        elif c == b'>':
            out.append(b'&gt;')
        elif c == b'"':
            out.append(b'&quot;')
        elif c == b'\n' and br:
            out.append(b'<br>')
        else:
            out.append(c)
    return b''.join(out)


def readable(text: str) -> str:
    """`text` with exactly the policy applied, computed independently: marks
    deleted, non-BMP and BMP private-use scalars collapsed to U+FFFD."""
    out = []
    for ch in text:
        cp = ord(ch)
        if ch in DROPPED:
            continue
        if cp > 0xFFFF or 0xE000 <= cp <= 0xF8FF:
            out.append(REPLACEMENT)
        else:
            out.append(ch)
    return ''.join(out)


class GlyphSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.binary = Path(temp.name) / 'glyph-safety'
        shared = REPO / 'source/shared'
        flags = shlex.split(subprocess.check_output(
            ['pkg-config', '--cflags', '--libs', 'libcjson'], text=True))
        subprocess.run([
            'cc', '-std=gnu99', '-Wall', '-Wextra', '-Werror', '-UNDEBUG',
            '-ffunction-sections', '-fdata-sections', '-Wl,--gc-sections',
            '-I' + str(shared),
            str(REPO / 'source/tests/native_glyph_safety.c'),
            str(shared / 'enil_html.c'), str(shared / 'enil_strbuf.c'),
            *flags, '-o', str(cls.binary)], check=True)

    @classmethod
    def escape_all(cls, cases, enabled):
        """[(esb_html_n, esb_html, esb_html_br_n, esb_html_br), ...] as bytes."""
        payload = [case if isinstance(case, bytes) else case.encode('utf-8')
                   for case in cases]
        data = subprocess.run(
            [str(cls.binary), '1' if enabled else '0'],
            input=str(len(payload)).encode('ascii') + b'\n' +
                  b''.join(case + b'\0' for case in payload),
            stdout=subprocess.PIPE, check=True).stdout
        fields = data.split(b'\0')
        assert fields[-1] == b'', 'harness output must end with a delimiter'
        fields = fields[:-1]
        assert len(fields) == 4 * len(payload), \
            'harness returned %d fields for %d cases' % (len(fields), len(payload))
        return [tuple(fields[i:i + 4]) for i in range(0, len(fields), 4)]

    @classmethod
    def render_pages(cls, cases, enabled):
        """The complete chat page (enil_html.c) built from each case, bytes."""
        return cls.run_fields('page', cases, enabled, 1, 'pages')

    @classmethod
    def run_fields(cls, prefix, cases, enabled, per_case, what):
        """Raw harness fields for any driver mode ('page', 'cmp', 'rm')."""
        payload = [case if isinstance(case, bytes) else case.encode('utf-8')
                   for case in cases]
        data = subprocess.run(
            [str(cls.binary), '%s%d' % (prefix, 1 if enabled else 0)],
            input=str(len(payload)).encode('ascii') + b'\n' +
                  b''.join(case + b'\0' for case in payload),
            stdout=subprocess.PIPE, check=True).stdout
        fields = data.split(b'\0')
        assert fields[-1] == b'', 'harness output must end with a delimiter'
        fields = fields[:-1]
        assert len(fields) == per_case * len(payload), \
            'harness returned %d %s for %d cases' % (
                len(fields), what, len(payload))
        return fields

    @classmethod
    def escape(cls, case, enabled, br=True):
        """One case's output as bytes from the requested flavour. The _n and
        strlen forms are asserted to agree (inputs never embed a NUL)."""
        html_n, html, br_n, html_br = cls.escape_all([case], enabled)[0]
        assert html_n == html, 'esb_html_n differs from esb_html'
        assert br_n == html_br, 'esb_html_br_n differs from esb_html_br'
        return br_n if br else html_n

    def check(self, text, enabled, br=True):
        """One case, decoded: only for inputs/outputs that are valid UTF-8."""
        return self.escape(text, enabled, br=br).decode('utf-8')

    def check_bytes(self, raw, enabled, br=True):
        """One case, raw bytes: for the malformed-UTF-8 inputs."""
        if isinstance(raw, str):
            raw = raw.encode('utf-8')
        return self.escape(raw, enabled, br=br)

    # --- 1 + 2: with the policy off, the escaper is the old byte loop -------
    def test_disabled_output_is_the_legacy_byte_loop(self):
        cases = [CRASH_TAIL_1, CRASH_TAIL_2, CRASH_PAGE_CODEPOINTS,
                 'Hello, world 0123456789',
                 '<script>alert("x & y")</script>',
                 'caf\u00e9 \u20ac \u00df \u0100',
                 '\u30c7\u30a3\u30d7\u30f3\u30c8 \u65e5\u672c\u8a9e',
                 '\U0001f929\U0001f600\U0001f6d2\U0010ffff',
                 '\u260e\ufe0e \u2764\ufe0f \U0001f468\u200d\U0001f469',
                 '&<>"&<>"\n\n', 'plain', '', '\n', 'a\tb\rc',
                 b'\xff\xfe\x80A', b'a\xf0\x9f\xa4b', b'\xe2\x98',
                 b'\xed\xa0\x80', b'\xf5\x80\x80\x80', b'\xc0\x80',
                 b'\xef\xbb\xbf']
        results = self.escape_all(cases, False)
        self.assertEqual(len(results), len(cases))
        for case, (n_out, s_out, nb_out, sb_out) in zip(cases, results):
            raw = case if isinstance(case, bytes) else case.encode('utf-8')
            self.assertEqual(n_out, legacy_html_escape(raw, False), raw)
            self.assertEqual(s_out, legacy_html_escape(raw, False), raw)
            self.assertEqual(nb_out, legacy_html_escape(raw, True), raw)
            self.assertEqual(sb_out, legacy_html_escape(raw, True), raw)
        # The crash payload really does still go through untouched today.
        self.assertEqual(self.check(CRASH_TAIL_1, False),
                         CRASH_TAIL_1.replace('\n', '<br>'))
        self.assertEqual(self.check(CRASH_TAIL_2, False),
                         CRASH_TAIL_2.replace('\n', '<br>'))

    def test_disabled_frozen_expectations(self):
        """Exact expected bytes for today's behaviour, written out here
        independently of both the C and the reference loop above."""
        self.assertEqual(self.check('a & b < c > d " e', False),
                         'a &amp; b &lt; c &gt; d &quot; e')
        self.assertEqual(self.check('one\ntwo', False), 'one<br>two')
        self.assertEqual(self.check('one\ntwo', False, br=False), 'one\ntwo')
        self.assertEqual(self.check(CRASH_TAIL_1, False),
                         '\u3054\u6765\u5e97\u304a\u5f85\u3061\u3057\u3066'
                         '\u307e\u3059\U0001f929')
        self.assertEqual(self.check(CRASH_TAIL_2, False),
                         '\u30c7\u30a3\u30d7\u30f3\u30c8\u4ee3\u3005'
                         '\u6728\u5e97<br>\u260e\ufe0e03-6276-7821')
        self.assertEqual(self.check('\u30c7', False), '\u30c7')
        self.assertEqual(self.check_bytes('\U0001f929', False),
                         b'\xf0\x9f\xa4\xa9')
        self.assertEqual(self.check_bytes('\u260e\ufe0e', False),
                         b'\xe2\x98\x8e\xef\xb8\x8e')

    # --- 2: enabled, the exact kill sequence --------------------------------
    def test_enabled_replaces_the_uncovered_emoji(self):
        self.assertEqual(self.check_bytes('\U0001f929', True), b'\xef\xbf\xbd')
        self.assertEqual(self.check(CRASH_TAIL_1, True),
                         '\u3054\u6765\u5e97\u304a\u5f85\u3061\u3057\u3066'
                         '\u307e\u3059\ufffd')

    def test_enabled_strips_vs15_and_keeps_the_base(self):
        self.assertEqual(self.check_bytes('\u260e\ufe0e', True),
                         b'\xe2\x98\x8e')
        self.assertEqual(self.check(CRASH_TAIL_2, True),
                         '\u30c7\u30a3\u30d7\u30f3\u30c8\u4ee3\u3005'
                         '\u6728\u5e97<br>\u260e03-6276-7821')

    # --- 3: marks dropped, astral scalars replaced --------------------------
    def test_enabled_drops_cluster_forcing_marks(self):
        for cp in (0xFE00, 0xFE0E, 0xFE0F, 0xE0100, 0xE01EF, 0x20E3, 0x200D):
            for tail in ('\u30c7', 'a', ''):
                self.assertEqual(self.check(chr(cp) + tail, True), tail,
                                 'U+%04X should be dropped' % cp)
                self.assertEqual(self.check(tail + chr(cp), True), tail,
                                 'U+%04X should be dropped' % cp)
        # Real clusters lose only the marks, never the base.
        self.assertEqual(self.check('1\ufe0f\u20e3', True), '1')
        self.assertEqual(self.check('\u2764\ufe0f', True), '\u2764')
        self.assertEqual(self.check('\u2764\ufe0f\u4e00', True), '\u2764\u4e00')
        # Family ZWJ sequence: both faces are astral, so both become U+FFFD
        # and the joiner is gone — no ClusterMatching requirement is left.
        self.assertEqual(self.check('\U0001f468\u200d\U0001f469', True),
                         REPLACEMENT + REPLACEMENT)

    def test_enabled_replaces_every_non_bmp_scalar(self):
        for cp in (0x10000, 0x10001, 0x1F600, 0x1F929, 0x1F6D2, 0x20000,
                   0xE0001, 0x10FFFD, 0x10FFFF):
            self.assertEqual(self.check(chr(cp), True), REPLACEMENT,
                             'U+%X should become U+FFFD' % cp)
            self.assertEqual(self.check('a' + chr(cp) + 'b', True),
                             'a' + REPLACEMENT + 'b')
            self.assertEqual(self.check_bytes(chr(cp), True, br=False),
                             b'\xef\xbf\xbd')

    def test_enabled_replaces_bmp_private_use_only(self):
        for cp in (0xE000, 0xE010, 0xF000, 0xF8FF):
            self.assertEqual(self.check(chr(cp), True), REPLACEMENT,
                             'U+%X should become U+FFFD' % cp)
        # Nothing around the private-use area moves.
        for cp in (0x2c00, 0x3000, 0xD7FF, 0xF900, 0xFDCF, 0xFDEF, 0xFFFD,
                   0xFFFE, 0xFFFF):
            self.assertEqual(self.check(chr(cp), True), chr(cp),
                             'U+%X must pass through' % cp)

    # --- 4: everything else is untouched, escapes included ------------------
    def test_enabled_preserves_ordinary_text(self):
        kept = ['ASCII only: abc XYZ 0189 !@#$%^*()_+-=[]{};:,./?|~`',
                'tab\there\r\nand trailing space ',
                'caf\u00e9 na\u00efve \u20ac \u00df \u0100\u0101 \u0301',
                '\u30c7\u30a3\u30d7\u30f3\u30c8\u4ee3\u3005\u6728\u5e97',
                '\u3042\u3044\u3046\u3048\u304a\u304b\u304d\u304f',
                '\u30a2\u30f3\u30c8\u30e1\u30cb\u30e5\u30bf',
                '\u4e00\u4e8c\u4e09\u56db\u4e94 \u6f22\u5b57\u6f22\u5b57',
                '\u3030 \u00a9 \u2122 \u25c6 \u260e \u263a \u2757 \u203c',
                '\u2193 \u2192 \u2026 \u201c\u201d\uff01\uff1f\u3001\u3002',
                '\u00a0\u3000\u200b\u2060', '']
        for text in kept:
            self.assertEqual(self.check(text, True),
                             readable(text).replace('\n', '<br>'), text)
            self.assertEqual(self.check(text, True, br=False),
                             readable(text), text)
        self.assertEqual(self.check('\U0001f929', False), '\U0001f929')

    def test_enabled_still_escapes_and_breaks(self):
        for text in ['a & b < c > d " e', '&amp;', '<>&"',
                     '\u30c7&\u30c7<\u30c7>\u30c7"\u30c7']:
            self.assertEqual(self.check(text, True),
                             readable(text).replace('&', '&amp;')
                             .replace('<', '&lt;').replace('>', '&gt;')
                             .replace('"', '&quot;'))
        self.assertEqual(self.check('a\nb', True), 'a<br>b')
        self.assertEqual(self.check('a\nb', True, br=False), 'a\nb')
        self.assertEqual(self.check('\n\n\n', True), '<br><br><br>')
        self.assertEqual(self.check('<b>\U0001f929</b>', True),
                         '&lt;b&gt;' + REPLACEMENT + '&lt;/b&gt;')
        self.assertEqual(self.check('\U0001f929\n\u260e\ufe0e', True),
                         REPLACEMENT + '<br>\u260e')

    # --- 5: malformed input never gets worse --------------------------------
    def test_enabled_passes_malformed_bytes_through(self):
        malformed = [b'\xf0\x9f\xa4',           # truncated 4-byte
                     b'\xe2\x98',               # truncated 3-byte
                     b'\xc3',                   # truncated 2-byte
                     b'\x80\x80',               # stray continuations
                     b'\xff\xfe',               # never valid
                     b'\xf5\x80\x80\x80',       # beyond U+10FFFF
                     b'\xf4\x90\x80\x80',       # beyond U+10FFFF
                     b'\xed\xa0\x80',           # lone surrogate
                     b'\xc0\x80',               # overlong NUL
                     b'\xe0\x80\x80',           # overlong
                     b'a\xf0\x9f\xa4b', b'\xe2\x98\x8e\xef',
                     b'\xe2\x98\x8e\xef\xb8']    # VS15 cut in half
        for raw in malformed:
            for br in (True, False):
                self.assertEqual(self.check_bytes(raw, True, br=br),
                                 legacy_html_escape(raw, br),
                                 'malformed bytes changed: %r' % raw)
        # Mixed input: the well-formed scalars take the policy, the broken
        # tail is copied through as-is and never completed or replaced.
        self.assertEqual(self.check_bytes('\u30c7'.encode('utf-8') + b'\xf0\x9f',
                                          True),
                         '\u30c7'.encode('utf-8') + b'\xf0\x9f')
        self.assertEqual(self.check_bytes(b'\xf0\x9f\xa4\xa9\xf0\x9f', True),
                         b'\xef\xbf\xbd\xf0\x9f')
        self.assertEqual(self.check_bytes(b'\xe2\x98\x8e\xef\xb8\x8e', True),
                         b'\xe2\x98\x8e')

    def test_enabled_output_never_holds_a_partial_sequence(self):
        # Every valid-UTF-8 input comes back as strict UTF-8 — no half-written
        # sequence, whatever the tail was (drop, replacement, or plain).
        for text in ['a\U0001f929', '\U0001f929', '\u260e\ufe0e', 'x\ufe0f',
                     '\U0001f929\U0001f600\U0001f468\u200d\U0001f469',
                     '\ue000\uf8ff\U000e0100', CRASH_TAIL_1 + CRASH_TAIL_2,
                     CRASH_PAGE_CODEPOINTS]:
            for br in (True, False):
                out = self.check_bytes(text, True, br=br)
                out.decode('utf-8')            # raises on a partial sequence
                self.assertEqual(out.decode('utf-8'),
                                 self.check(text, True, br=br))

    # --- 6: the real trigger message ---------------------------------------
    def test_crash_trigger_message_round_trips(self):
        for raw in (CRASH_TAIL_1, CRASH_TAIL_2):
            out = self.check(raw, True, br=False)
            self.assertNotIn('\U0001f929', out)
            for ch in out:
                self.assertNotIn(ch, DROPPED, 'U+%04X survived' % ord(ch))
                self.assertLessEqual(ord(ch), 0xFFFF,
                                     'non-BMP U+%X survived' % ord(ch))
            # Everything readable is preserved, in order: the astral scalars
            # collapsed to U+FFFD and the selectors deleted, nothing else.
            self.assertEqual(out, readable(raw))
            self.assertEqual(out.replace(REPLACEMENT, ''),
                             ''.join(c for c in raw if c not in DROPPED
                                     and ord(c) <= 0xFFFF))
        self.assertEqual(self.check(CRASH_TAIL_1, True),
                         '\u3054\u6765\u5e97\u304a\u5f85\u3061\u3057\u3066'
                         '\u307e\u3059\ufffd')
        self.assertEqual(self.check(CRASH_TAIL_2, True),
                         '\u30c7\u30a3\u30d7\u30f3\u30c8\u4ee3\u3005'
                         '\u6728\u5e97<br>\u260e03-6276-7821')

    # --- 7: regression guard over the crashing page's whole inventory -------
    def test_sanitized_crash_page_is_bmp_or_replacement(self):
        self.assertGreater(len(set(CRASH_PAGE_CODEPOINTS)), 200)
        self.assertIn('\U0001f929', CRASH_PAGE_CODEPOINTS)
        self.assertIn('\ufe0e', CRASH_PAGE_CODEPOINTS)
        out = self.check(CRASH_PAGE_CODEPOINTS, True, br=False)
        for ch in out:
            self.assertTrue(ord(ch) <= 0xFFFF or ch == REPLACEMENT,
                            'U+%X survived sanitizing' % ord(ch))
            self.assertNotIn(ch, DROPPED)
        # The inventory is unchanged, code point for code point and in order:
        # readable text kept, marks deleted, astral scalars collapsed.
        self.assertEqual(out, readable(CRASH_PAGE_CODEPOINTS))
        self.assertEqual(set(out), set(readable(CRASH_PAGE_CODEPOINTS)))
        # The phone line's own characters all survive (the fixture is a
        # first-occurrence inventory, so it is checked as a set, not a run).
        for ch in '03-6276-7821\u260e':
            self.assertIn(ch, out)
        self.assertNotIn('\ufe0f', out)
        self.assertNotIn('\ufe0e', out)
        self.assertNotIn('\u20e3', out)

    # --- end to end: the page the Legacy WebView is actually handed ---------
    def test_rendered_chat_page_is_safe_only_when_enabled(self):
        cases = [CRASH_TAIL_1, CRASH_TAIL_2,
                 CRASH_TAIL_1 + '\n' + CRASH_TAIL_2,
                 'plain & <text> only']
        off, on = self.render_pages(cases, False), self.render_pages(cases, True)
        for i, case in enumerate(cases):
            unsafe = off[i].decode('utf-8')
            safe = on[i].decode('utf-8')
            self.assertIn('<div class="enil-text">', unsafe)   # really rendered
            self.assertIn('<div class="enil-text">', safe)
            # Today's page carries the very scalars that abort the process.
            self.assertEqual('\U0001f929' in unsafe, '\U0001f929' in case)
            self.assertEqual('\ufe0e' in unsafe, '\ufe0e' in case)
            # The sanitised page is what CoreText has to be able to finish.
            for ch in safe:
                self.assertTrue(ord(ch) <= 0xFFFF or ch == REPLACEMENT,
                                'U+%X reached the page' % ord(ch))
                self.assertNotIn(ch, DROPPED)
            # Markup is untouched, and the readable text is still there.
            self.assertEqual(safe.count('<'), unsafe.count('<'))
            self.assertEqual(safe.count('>'), unsafe.count('>'))
            self.assertIn('<!DOCTYPE html>', safe)
            self.assertIn('</script></body></html>', safe)
            self.assertIn('ディプント代々木店', safe)      # sender name
            if '\u260e' in case:
                self.assertIn('\u260e', safe)
                self.assertIn('03-6276-7821', safe)
        # A page with nothing to sanitise is byte-identical in both modes.
        self.assertEqual(off[3], on[3])

    # --- policy is off unless the Legacy tier turns it on -------------------
    def test_toggle_changes_only_the_glyph_policy(self):
        """Both modes, every escaper flavour, against literal bytes — never
        against another run of the same binary, which would pass whatever the
        policy did."""
        cases = ['\U0001f929', '\u260e\ufe0e', 'plain & text\n',
                 '\u30c7\u30a3\u30d7\u30f3\u30c8', '\u2764\ufe0f']
        # (enabled output, disabled output) per case, as
        # (esb_html_n, esb_html, esb_html_br_n, esb_html_br).
        want_on = [
            (b'\xef\xbf\xbd', b'\xef\xbf\xbd', b'\xef\xbf\xbd', b'\xef\xbf\xbd'),
            (b'\xe2\x98\x8e', b'\xe2\x98\x8e', b'\xe2\x98\x8e', b'\xe2\x98\x8e'),
            (b'plain &amp; text\n', b'plain &amp; text\n',
             b'plain &amp; text<br>', b'plain &amp; text<br>'),
            (b'\xe3\x83\x87\xe3\x82\xa3\xe3\x83\x97\xe3\x83\xb3\xe3\x83\x88',) * 4,
            (b'\xe2\x9d\xa4', b'\xe2\x9d\xa4', b'\xe2\x9d\xa4', b'\xe2\x9d\xa4'),
        ]
        want_off = [
            (b'\xf0\x9f\xa4\xa9', b'\xf0\x9f\xa4\xa9',
             b'\xf0\x9f\xa4\xa9', b'\xf0\x9f\xa4\xa9'),
            (b'\xe2\x98\x8e\xef\xb8\x8e', b'\xe2\x98\x8e\xef\xb8\x8e',
             b'\xe2\x98\x8e\xef\xb8\x8e', b'\xe2\x98\x8e\xef\xb8\x8e'),
            (b'plain &amp; text\n', b'plain &amp; text\n',
             b'plain &amp; text<br>', b'plain &amp; text<br>'),
            (b'\xe3\x83\x87\xe3\x82\xa3\xe3\x83\x97\xe3\x83\xb3\xe3\x83\x88',) * 4,
            (b'\xe2\x9d\xa4\xef\xb8\x8f', b'\xe2\x9d\xa4\xef\xb8\x8f',
             b'\xe2\x9d\xa4\xef\xb8\x8f', b'\xe2\x9d\xa4\xef\xb8\x8f'),
        ]
        on = self.escape_all(cases, True)
        off = self.escape_all(cases, False)
        self.assertEqual(on, want_on)
        self.assertEqual(off, want_off)
        # Text the policy does not act on is identical in both modes, which is
        # what keeps iOS and the WKWebView tiers byte-identical.
        for i in (2, 3):
            self.assertEqual(on[i], off[i])
            self.assertEqual(on[i], want_on[i])

    # --- boundaries: everything just outside a policy range must survive ----
    def test_policy_boundaries_are_exact(self):
        """Both sides of every range the policy acts on, checked code point by
        code point against literal expectations. Widen (or narrow) a bound by
        one and the neighbour on that side flips its outcome, so this fails:
        FE00->FE10 eats U+FE10, E0100->E00FF eats U+E00FF, E01EF->E01F0 eats
        U+E01F0, and 20E3/200D growing one step either way eats U+20E2,
        U+20E4, U+200C or U+200E. U+E00FF/U+E01F0 sit outside the variation
        selectors but above the BMP, so they are REPLACED rather than kept —
        an off-by-one would delete them, which is a different answer."""
        for cp, action in POLICY_BOUNDARY:
            for surround in ('', 'a', '\u30c7', '\n'):
                case = surround + chr(cp) + surround
                want = readable(case).replace('\n', '<br>')
                self.assertEqual(self.check(case, True), want,
                                 'U+%04X (%s) wrong in %r' % (cp, action, surround))
                self.assertEqual(self.check(case, True, br=False),
                                 readable(case),
                                 'U+%04X (%s) wrong in %r' % (cp, action, surround))
                self.assertEqual(self.check_bytes(case, True, br=False),
                                 readable(case).encode('utf-8'),
                                 'U+%04X (%s) bytes wrong' % (cp, action))
                self.assertEqual(self.check_bytes(case, True), want.encode('utf-8'),
                                 'U+%04X (%s) <br> bytes wrong' % (cp, action))
                if action == 'keep':      # explicit: the bytes are untouched
                    self.assertEqual(self.check_bytes(case, True, br=False),
                                     case.encode('utf-8'),
                                     'U+%04X must pass through unchanged' % cp)
                # The same code point must be untouched with the policy off.
                self.assertEqual(self.check_bytes(case, False, br=False),
                                 legacy_html_escape(case.encode('utf-8'), False),
                                 'policy off changed U+%04X' % cp)

    # --- esb_glyph_sanitize() is the escaper's policy, minus escaping -------
    def test_glyph_sanitize_matches_the_html_policy_exactly(self):
        """The JS-string helper and the HTML escaper share one per-scalar
        policy (esb_glyph_policy()), so for every input:

            esb_glyph_sanitize(x) == readable(x)
            esb_html_n(x)         == html_escape(esb_glyph_sanitize(x))
            esb_html_br_n(x)      == html_escape(esb_glyph_sanitize(x), br)

        HTML escaping is the ONLY difference between them. Edit a range in one
        consumer and not the other, or let the helper start escaping, and this
        fails — for the whole BMP plus astral samples, not just a few cases.
        """
        for enabled in (False, True):
            for case in list(POLICY_EQUIV_CASES) + [POLICY_SWEEP]:
                raw = case.encode('utf-8')
                san, html, html_br = self.run_fields('cmp', [case], enabled,
                                                     3, 'fields')
                if enabled:
                    self.assertEqual(san, readable(case).encode('utf-8'),
                                     'esb_glyph_sanitize drifted from the '
                                     'policy: %r' % case[:40])
                else:
                    self.assertEqual(san, raw,
                                     'policy off must copy verbatim: %r' % case[:40])
                # The drift check itself, independent of the policy reference.
                self.assertEqual(html_escape(san, False), html,
                                 'esb_html_n != escape(sanitize(x)): %r' % case[:40])
                self.assertEqual(html_escape(san, True), html_br,
                                 'esb_html_br_n != escape(sanitize(x)): %r' % case[:40])
                if not enabled:
                    self.assertEqual(html, legacy_html_escape(raw, False))
                    self.assertEqual(html_br, legacy_html_escape(raw, True))

    # --- Major 2: the group read-receipt label reaches the DOM via JS -------
    def test_group_read_marker_js_is_policy_sanitized(self):
        """setReadMarkerForReader() hands the reader's display name to
        document.createTextNode() inside the page, so esb_html() never sees it
        and the SSE group read-receipt path used to deliver the crash scalars
        unsanitized. With the policy ON the emitted JS must carry nothing the
        Legacy glyph encoder will recurse on; with it OFF the name must be
        byte-for-byte what it always was — iOS and the WKWebView tiers must not
        change behaviour."""
        prefix = b'setReadMarkerForReader("u_glyphprobe0","'
        suffix = b'","m1")'
        all_on = self.run_fields('rm', GROUP_RECEIPT_NAMES, True, 1, 'js')
        all_off = self.run_fields('rm', GROUP_RECEIPT_NAMES, False, 1, 'js')
        for name, on, off in zip(GROUP_RECEIPT_NAMES, all_on, all_off):
            raw = name.encode('utf-8')
            # No JS-escaped characters in the fixtures, so the only transform
            # under test is the glyph policy.
            self.assertFalse(any(c in name for c in '"\\\n\r'), repr(name))
            for js in (on, off):
                self.assertTrue(js.startswith(prefix), js)
                self.assertTrue(js.endswith(suffix), js)
            self.assertEqual(off, prefix + raw + suffix,
                             'policy off must pass the name through: %r' % name)
            self.assertEqual(on, prefix + readable(name).encode('utf-8') + suffix,
                             'name not sanitized to policy: %r' % name)
            emitted = on[len(prefix):-len(suffix)].decode('utf-8')
            for ch in emitted:
                self.assertLessEqual(ord(ch), 0xFFFF,
                                     'astral U+%X reaches createTextNode' % ord(ch))
                self.assertFalse(0xFE00 <= ord(ch) <= 0xFE0F,
                                 'U+%04X reaches createTextNode' % ord(ch))
                self.assertNotIn(ch, DROPPED, 'U+%04X survived' % ord(ch))
        # Byte-level, for the very sequences that aborted the process.
        joined = b''.join(all_on)
        for raw, what in ((b'\xf0\x9f\xa4\xa9', 'U+1F929'),
                          (b'\xf0\x9f\x91\xa8', 'U+1F468'),
                          (b'\xef\xb8\x8f', 'U+FE0F VS16'),
                          (b'\xef\xb8\x8e', 'U+FE0E VS15'),
                          (b'\xe2\x80\x8d', 'U+200D ZWJ'),
                          (b'\xe2\x83\xa3', 'U+20E3 keycap')):
            self.assertNotIn(raw, joined, '%s survived' % what)
        self.assertIn(b'\xe2\x98\x8e', joined)       # U+260E survives as the base
        # Literal expectations for the two crash scalars, both modes.
        self.assertEqual(self.run_fields('rm', ['\U0001f929'], True, 1, 'js'),
                         [prefix + b'\xef\xbf\xbd' + suffix])
        self.assertEqual(self.run_fields('rm', ['\U0001f929'], False, 1, 'js'),
                         [prefix + b'\xf0\x9f\xa4\xa9' + suffix])
        self.assertEqual(self.run_fields('rm', ['\u260e\ufe0e'], True, 1, 'js'),
                         [prefix + b'\xe2\x98\x8e' + suffix])
        self.assertEqual(self.run_fields('rm', ['\u260e\ufe0e'], False, 1, 'js'),
                         [prefix + b'\xe2\x98\x8e\xef\xb8\x8e' + suffix])
        # An unnamed reader falls back to the mid (ASCII) — same in both modes.
        self.assertEqual(self.run_fields('rm', [''], True, 1, 'js'),
                         [prefix + b'u_glyphprobe0' + suffix])
        self.assertEqual(self.run_fields('rm', [''], False, 1, 'js'),
                         [prefix + b'u_glyphprobe0' + suffix])


if __name__ == '__main__':
    unittest.main()
