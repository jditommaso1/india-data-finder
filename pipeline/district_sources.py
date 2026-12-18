"""Where each district income file came from. Many of these sites do not answer from outside India,
so most links go to the Internet Archive's copy of the state's own file."""
from __future__ import annotations

ARCHIVE = "https://web.archive.org/web/"


def _bihar() -> dict[str, tuple[str, str]]:
    stamps = {"2011-12": "20260413231545/http", "2012-13": "20260116134752/http", "2013-14": "20260414001034/http", "2014-15": "20260414004142/http",
              "2015-16": "20260116013625/http", "2016-17": "20260116081926/http", "2017-18": "20260115135207/http", "2018-19": "20260413231027/http",
              "2019-20": "20260115123829/http", "2020-21": "20260116151340/http", "2021-22": "20260226090409/https", "2022-23": "20260226090404/https",
              "2023-24": "20260226090348/https"}
    return {f"bihar-{y}.pdf": (f"District Domestic Product at a Glance, {y}, Directorate of Economics and Statistics, Bihar",
                               f"{ARCHIVE}{s}://dse.bihar.gov.in/DDP/BASE%20YEAR-2011-2012/DDP-{y}.pdf") for y, s in stamps.items()}


def _uttar_pradesh() -> dict[str, tuple[str, str]]:
    out = {}
    title = "{} at {} prices, {}, Economics and Statistics Division, Uttar Pradesh"
    long = {"GDDP": "Gross District Domestic Product", "NDDP": "Net District Domestic Product"}
    for k in long:
        for p in ("Constant", "Current"):
            for y in ("2012-13", "2016-17"):
                out[f"up-{y}-{k}-{p}.xlsx"] = (title.format(long[k], p.lower(), y), f"{ARCHIVE}2019/http://updes.up.nic.in:80/esd/STATE_ACC_STATISTICS/"
                                              f"NDDP_&_GDDP/{y}/{k}-{p}%20(New%20Base-2011-12)-{y}.xlsx")
            base = f"{ARCHIVE}2026/https://updes.up.nic.in/updes/data/annual_stats/ddp/"
            out[f"up-2018_19-{k}_{p.upper()}_2018_19.xlsx"] = (title.format(long[k], p.lower(), "2018-19"), f"{base}2018_19/{k}_{p.upper()}_2018_19.xlsx")
            out[f"up-2019_20-revised-{k}_{p}.xlsx"] = (title.format(long[k], p.lower(), "2019-20 (revised)"), f"{base}2019_20/revised/{k}%20{p}.xlsx")
            for y in ("2020_21", "2021_22"):
                out[f"up-{y}-{k}_{p}.xlsx"] = (title.format(long[k], p.lower(), y.replace("_", "-")), f"{base}{y}/{k}%20{p}.xlsx")
    out["up-book-2019-20.pdf"] = ("District Domestic Product Estimates, 2019-20 (in Hindi), Economics and Statistics Division, Uttar Pradesh",
                                  f"{ARCHIVE}20210807221133/http://updes.up.nic.in/esd/STATE_ACC_STATISTICS/NDDP_&_GDDP/2019-20/DDP2019-20%20M21.pdf")
    return out


_KAR = "Directorate of Economics and Statistics, Karnataka"

SOURCES: dict[str, tuple[str, str]] = {
    "arunachal-2022.pdf": ("District Domestic Product of Arunachal Pradesh, 2022, Directorate of Economics and Statistics, Arunachal Pradesh",
                           f"{ARCHIVE}20250407102317/https://ecostatistics.arunachal.gov.in/State%20Publications/769708DDP%20%202022%20for%20publication.pdf"),
    "himachal-2015-16.pdf": ("District Domestic Product of Himachal Pradesh, 2011-12 to 2015-16, Economics and Statistics Department, Himachal Pradesh",
                             f"{ARCHIVE}20190423105527/http://himachalservices.nic.in/economics/pdf/distt_dp_2015-16.pdf"),
    "karnataka-2014-15.pdf": (f"District Domestic Product, 2014-15 (in Kannada), {_KAR}", f"{ARCHIVE}20170620024602/http://des.kar.nic.in/docs/sip/DDP%202014-15.pdf"),
    "karnataka-2016-17.pdf": (f"District Domestic Product, 2016-17, {_KAR}", f"{ARCHIVE}20201223070241/https://des.kar.nic.in/docs/sip/DDP%202016-17.pdf"),
    "karnataka-2018-19.pdf": (f"District Domestic Product, 2018-19, {_KAR}",
                              f"{ARCHIVE}20220626050519/https://des.karnataka.gov.in/storage/pdf-files/SIP/DDP%202018-19%20ENG.pdf"),
    "karnataka-2021-22.pdf": (f"District Domestic Product, 2021-22, {_KAR}",
                              f"{ARCHIVE}20231002200854/https://des.karnataka.gov.in/storage/pdf-files/SIP/DDP%20202122%20Eng%20(1).pdf"),
    "karnataka-es-2019-20.pdf": ("Economic Survey of Karnataka 2019-20, Appendix 2.6",
                                 f"{ARCHIVE}20220308073908/https://des.karnataka.gov.in/storage/pdf-files/Economic%20Survey_2019-20_Eng1.pdf"),
    "karnataka-es-2021-22.pdf": ("Karnataka Economic Survey 2021-22, Table 2.8",
                                 f"{ARCHIVE}20220306130216/https://des.karnataka.gov.in/storage/pdf-files/KARNATAKA%20ECONOMIC%20SURVEY%202021-22-M2_ENG_FINAL.pdf"),
    "kerala-1778.pdf": ("District Domestic Product of Kerala, 2011-12 to 2023-24, Department of Economics and Statistics, Kerala",
                        "https://www.ecostat.kerala.gov.in/storage/publications/1778.pdf"),
    "mp-2020-21.pdf": ("Estimates of District Domestic Product, Madhya Pradesh, 2020-21, Directorate of Economics and Statistics, Madhya Pradesh",
                       f"{ARCHIVE}20221212225624/http://des.mp.gov.in/Portals/0/ESTIMATES_DISTRICT_DOMESTIC_PRODUCTS_MP_2020-2021.pdf"),
    "maharashtra-ddp-2022-23.pdf": ("District Domestic Product of Maharashtra, 2022-23, Directorate of Economics and Statistics, Maharashtra",
                                    "https://mahaces.maharashtra.gov.in/files/report/DDP_2022-23_002.pdf"),
    "maharashtra-es-2025-26.pdf": ("Economic Survey of Maharashtra 2025-26, Annexure 3.9", "https://mls.org.in/PDF2026/budjet/ESM_25_26_Eng%20Book.pdf"),
    "odisha-2004-05.xls": ("District Domestic Product, base 2004-05, Directorate of Economics and Statistics, Odisha",
                           f"{ARCHIVE}20220325023646/http://www.desorissa.nic.in/pdf/DDP-%202004-05%20Base.xls"),
    "puducherry.pdf": ("District Domestic Product, Directorate of Economics and Statistics, Puducherry",
                       "https://statistics.py.gov.in/sites/default/files/sss-district-domestic-product.pdf"),
    "punjab-2011-17.pdf": ("District Domestic Product of Punjab, 2011-12 to 2016-17, Economic and Statistical Organisation, Punjab",
                           f"{ARCHIVE}20220701154824/https://esopb.gov.in/static/PDF/Publications/State-Income/DDP-2011-12TO2016-17.pdf"),
    "rajasthan-2020-21.pdf": ("Estimates of District Domestic Product, 2011-12 to 2020-21, Directorate of Economics and Statistics, Rajasthan",
                              f"{ARCHIVE}20220806103815/https://plan.rajasthan.gov.in/content/dam/planning-portal/Directorate%20of%20Economics%20and%20Statistics/"
                              "Division/Finance%20and%20State%20Income/GDDP%20NDDP%20PCI%202020-21%20AE.pdf"),
    "tn-stateincome.pdf": ("Statistical Hand Book of Tamil Nadu 2021-22, Table 34.4, Department of Economics and Statistics, Tamil Nadu",
                           f"{ARCHIVE}20241215151054/https://des.tn.gov.in/sites/default/files/2024-11/34%20stateincome_0.pdf"),
    "telangana-outlook-2023.pdf": ("Telangana Socio Economic Outlook 2023, Annexures 15 and 16",
                                   "https://des.telangana.gov.in/publications/Telangana-Socio-Economic-Outlook-2023.pdf"),
    "telangana-outlook-2024.pdf": ("Telangana Socio Economic Outlook 2024, Annexures 15 and 16",
                                   "https://des.telangana.gov.in/publications/Socio%20Economic%20Outlook-2024.pdf"),
    "uttarakhand-2011-22.pdf": ("Estimates of District Domestic Product of Uttarakhand, 2011-12 to 2021-22, Directorate of Economics and Statistics, Uttarakhand",
                                "https://cdnbbsr.s3waas.gov.in/s3a9365bd906e11324065c35be476beb0c/uploads/2025/04/20250619137084423.pdf"),
    "wb-2014-15.pdf": ("State Domestic Product and District Domestic Product of West Bengal, 2014-15, Bureau of Applied Economics and Statistics, West Bengal",
                       "https://www.nitiforstates.gov.in/public-assets/Policy/policy_files/RSS1154M000550.pdf"),
    **_bihar(),
    **_uttar_pradesh(),
}

# What a reader should know about each state's figures, beyond what the checks say.
NOTES: dict[str, list[str]] = {
    "Arunachal Pradesh": ["The state gives some districts together: Lower Subansiri with Kurung Kumey and Kra Daadi, the two Dibang Valley districts, Lohit with Anjaw and Namsai, and Tirap with Longding."],
    "Himachal Pradesh": ["This edition gives current prices only, and ends in 2015-16."],
    "Karnataka": ["No file was found for 2011-12 to 2013-14, 2015-16 or 2020-21. 2017-18 and 2019-20 come from the Economic Survey.",
                  "Vijayanagara, made from part of Ballari in 2021, is not given separately."],
    "Kerala": ["For 2020-21 at constant prices the state prints net product above gross product for Pathanamthitta and Alappuzha. Both are shown as printed."],
    "Madhya Pradesh": ["Agar Malwa and Niwari, the state's newest districts in these years, are not given separately."],
    "Maharashtra": ["The state gives Mumbai City and Mumbai Suburban together, and Thane with Palghar.",
                    "From 2021-22, gross product and per capita income come from the Economic Survey 2025-26. Net product comes from an earlier report, so it has not had the same revisions.",
                    "Renamed districts: Ahilyanagar was Ahmednagar, Chhatrapati Sambhajinagar was Aurangabad, and Dharashiv was Osmanabad."],
    "Odisha": ["These are the state's older estimates (base 2004-05). They cannot be compared with the newer series for other states."],
    "Puducherry": ["Mahe and Yanam are counted with Puducherry. Only gross product at current prices is published.",
                   "The book's per capita figures are left out: they divide each region's product by the population of the whole territory."],
    "Tamil Nadu": ["The handbook gives net product only, for the 32 districts that existed before the splits of 2019."],
    "Telangana": ["In 2021 Warangal Urban became Hanumakonda and Warangal Rural became Warangal, with some land moved between them. The old and new districts are kept apart."],
    "Uttar Pradesh": ["No file was found for 2011-12 or 2013-14 to 2015-16. Prayagraj was Allahabad and Ayodhya was Faizabad until 2018.",
                      "The state’s own population projection has Etah shrinking by about 5% a year, which lifts its per capita income."],
    "Uttarakhand": ["The state prints no total for these tables, so the state line is the sum of its districts.",
                    "For U S Nagar (Udham Singh Nagar), net product at constant prices falls by 45% in 2019-20 and then recovers. In the district's own table the fall is all in manufacturing, for that one year, so it looks like a slip in the state's book. It is shown as printed."],
    "West Bengal": ["These are the state's older estimates (base 2004-05). They cannot be compared with the newer series for other states."],
}

# States with no figures here, and why.
MISSING = {
    "Published, but the official file could not be downloaded": ["Andhra Pradesh", "Jharkhand"],
    "No official district figures found yet": ["Assam", "Chhattisgarh", "Goa", "Gujarat", "Haryana", "Jammu and Kashmir", "Manipur", "Meghalaya", "Mizoram",
                                               "Nagaland", "Sikkim", "Tripura"],
    "Not searched for yet": ["the other union territories"],
}
