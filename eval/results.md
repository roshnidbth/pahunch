## Matching messy references (24 cases)

Run on Google Colab with the open-source Superlinked SIE server (CPU runtime), 7 Dec 2026: python -m eval.run_eval.

| Set | Cases | Fuzzy string match | SIE (bge-m3 + reranker) |
|---|---|---|---|
| items | 15 | 60% | 87% |
| customers | 9 | 67% | 100% |
| **all** | 24 | **62%** | **92%** |

| Reference | Expected | Fuzzy | SIE | SIE confidence / status |
|---|---|---|---|---|
| Sariya 10mm wala | TMT-10 | NONE ❌ | TMT-10 ✅ | 0.93 matched |
| TMT saria 10 Fe-500D | TMT-10 | NONE ❌ | TMT-10 ✅ | 0.97 matched |
| TMT 12 mm Fe 500 | TMT-12 | TMT-12 ✅ | TMT-12 ✅ | 0.99 matched |
| barah mm ka saria | TMT-12 | NONE ❌ | NONE ❌ | 0.49 ambiguous (asks) |
| 16mm rebar bundle | TMT-16 | NONE ❌ | TMT-16 ✅ | 0.88 matched |
| solah mm sariya | TMT-16 | NONE ❌ | NONE ❌ | 0.29 ambiguous (asks) |
| 2" GI pipe medium | GIP-50 | GIP-50 ✅ | GIP-50 ✅ | 0.99 matched |
| 50 NB galvanised pipe | GIP-50 | GIP-50 ✅ | GIP-50 ✅ | 0.89 matched |
| 1 inch galvanised pipe | GIP-25 | GIP-25 ✅ | GIP-25 ✅ | 0.7 matched |
| पाइप एक इंच वाला | GIP-25 | GIP-25 ✅ | GIP-25 ✅ | 0.99 matched |
| angle 50x50 | MSA-50 | MSA-50 ✅ | MSA-50 ✅ | 0.99 matched |
| MS angle patti 50 mm | MSA-50 | MSA-50 ✅ | MSA-50 ✅ | 0.97 matched |
| binding tar 18 no. | BWR-18 | BWR-18 ✅ | BWR-18 ✅ | 0.85 matched |
| बाँधने वाला तार | BWR-18 | NONE ❌ | BWR-18 ✅ | 0.98 matched |
| cement 50 kg bag | NONE | NONE ✅ | NONE ✅ | 0.0 no match |
| Sharma ji Raipur wale | C-101 | NONE ❌ | C-101 ✅ | 0.91 matched |
| Rakesh Sharma | C-101 | C-101 ✅ | C-101 ✅ | 0.98 matched |
| Vivek bhai Jabalpur | C-105 | C-105 ✅ | C-105 ✅ | 0.87 matched |
| Patel sanitary Indore | C-102 | NONE ❌ | C-102 ✅ | 0.97 matched |
| Deccan Infra Hyderabad | C-103 | C-103 ✅ | C-103 ✅ | 0.99 matched |
| Manoj Gupta Bhopal | C-104 | C-104 ✅ | C-104 ✅ | 0.99 matched |
| गुप्ता बिल्डर्स भोपाल | C-104 | NONE ❌ | C-104 ✅ | 0.99 matched |
| Kumar Steels Akola | NONE | NONE ✅ | NONE ✅ | 0.0 no match |
| Agarwal Cement Nagpur | NONE | NONE ✅ | NONE ✅ | 0.0 no match |

The two SIE misses are sizes written as Hindi words ("barah", "solah"): confidence was too low, so Pahunch asks instead of guessing.
