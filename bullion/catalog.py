"""Every source the system knows about: its category, and how its data gets in.

  native   = the product exports to BigQuery itself (set up in that product's settings)
  transfer = BigQuery Data Transfer Service connector (setup/create_transfers.py)
  job      = custom code in bullion/sources, run nightly by the Cloud Run job

Adding a new kind of source = one entry here (plus code in bullion/sources if it's a job).
"""

CATALOG = {
    # key              category                 path
    "ga4":             ("Web analytics",        "native"),
    "clarity":         ("Web analytics",        "job"),
    "gsc":             ("Search",               "native"),
    "bing":            ("Search",               "job"),
    "google_ads":      ("Paid ads",             "transfer"),
    "meta_ads":        ("Paid ads",             "transfer"),
    "tiktok_ads":      ("Paid ads",             "job"),
    "merchant_center": ("Product feed",         "transfer"),
    "shopify":         ("Commerce",             "transfer"),
    "subscriptions":   ("Subscriptions",        "job"),
    "reviews":         ("Reviews",              "job"),
    "klaviyo":         ("Email + SMS",          "transfer"),
    "meta_organic":    ("Organic social",       "job"),
    "tiktok_organic":  ("Organic social",       "job"),
    "tiktok_shop":     ("Affiliates + creators", "job"),
    "salience":        ("AI visibility",        "job"),
}


# Implementations a source key can switch to with `source:` in a client's YAML.
ALTERNATES = {"gsc": ["gsc_api"], "subscriptions": ["vendor_export"], "reviews": ["vendor_export"],
              "salience": ["vendor_export"]}


def path_for(key: str, impl: str) -> str:
    """How a client's source gets in. A block with `source: vendor_export` is a job
    even if the key is normally something else."""
    if impl != key:
        return "job"
    if key not in CATALOG:
        return "job"  # new custom sources default to job
    return CATALOG[key][1]
