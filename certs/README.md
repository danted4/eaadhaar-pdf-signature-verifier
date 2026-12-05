# Bundled trust roots

The CCA India root certificates this app trusts, from the Controller of Certifying Authorities ([cca.gov.in/root_certificate.html](https://cca.gov.in/root_certificate.html)). Every certificate carries its own validity dates, and the app enforces a root's dates too (`_anchors` in `app/verify.py`), so an expired root never makes anything valid "now". The expired roots are only used when a signature carries a trusted timestamp from while they were valid, and so that an old document is reported as "a certificate in the chain expired" instead of "does not chain".

| File | Root | Valid | SHA-256 of the DER certificate (the files are PEM, so hash the decoded DER, not the file) |
|---|---|---|---|
| `CCAIndia2022.cer` | CCA India 2022 | 2022-02-02 to 2042-02-02 | `9a3fd3176798e842ddcb12c262f11cfacca70a8b84c6ea6fda30842a95a94cd8` |
| `CCAIndia2022SPL.cer` | CCA India 2022 SPL | 2022-09-20 to 2042-09-20 | `b724689b79b2ef9421ef8f5cc733eb093851b170ee715177005a09f226d8c91a` |
| `CCAIndia2014.cer` | CCA India 2014 (expired) | 2014-03-05 to 2024-03-05 | `60109bc6c38328598a112c7a25e38b0f23e5a7511cb815fb64e0c4ff05db7df7` |
| `CCAIndia2011.cer` | CCA India 2011 (expired) | 2011-03-11 to 2016-03-11 | `2d66a702ae81ba03af8cff55ab318afa919039d9f31b4d64388680f81311b65a` |

Sources: `https://cca.gov.in/cca/sites/default/files/files/<file>` (`CCAIndia2022.cer`, `CCAIndia2022SPL.cer`, `CCAIndia2014.cer`, `cca india 2011.cer`), downloaded 2026-12-05. Each self-signature was verified, and the 2022 files served there are byte-identical to the ones bundled since v2.3.2.

**Not bundled:** CCA India 2015 SPL. The copy cca.gov.in serves (`CCAIndia2015.cer`) fails its own self-signature check, so it can't be confirmed authentic. CCA India 2007 and the 2002 root are also left out: they expired by 2015, and nothing signed under them can be checked today.

`tests/test_verify.py` checks every bundled file against the fingerprints above, and that at least one root is valid today. To add a root: put the file here, add it to `CCA_ROOTS` in `app/verify.py` and add a row above.
