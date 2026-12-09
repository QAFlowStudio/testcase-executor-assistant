"""Shared schema constants and validation primitive."""
SCHEMA_VERSION = 1
CATEGORIES = {"product_defect","test_data","environment","network","api_contract","ui_locator","assertion_ambiguity","tooling","authorization","unknown"}
ACTIONS = {"CONTINUE","RECONCILE","RETRY_ONCE","BLOCK","INVESTIGATE","HUMAN_REVIEW","STOP"}
SEVERITY_WEIGHT = {"info":0.25,"low":0.5,"medium":0.75,"high":1.0,"critical":1.0}
def require(condition, message):
    if not condition:
        raise ValueError(message)
_require = require
