"""
Run once to find your Blotato account IDs.
Usage: python get_blotato_accounts.py
"""
import json
from modules.blotato_poster import get_account_ids
import config

if not config.BLOTATO_API_KEY:
    print("ERROR: Set BLOTATO_API_KEY in your .env file first")
    raise SystemExit(1)

data = get_account_ids()
accounts = data if isinstance(data, list) else data.get("items", [])
print("\n=== Your Blotato Connected Accounts ===\n")
for acc in accounts:
    print(f"Platform : {acc.get('platform', '?').upper()}")
    print(f"AccountId: {acc.get('id', '?')}")
    print(f"Username : {acc.get('username') or acc.get('fullname', '?')}")
    if acc.get('subaccounts'):
        for sub in acc['subaccounts']:
            print(f"  Subaccount: {sub.get('id')} — {sub.get('name')}")
    print()

print("=== Copy these into your GitHub Secrets ===")
print("BLOTATO_IG_ACCOUNT_ID = <Instagram account id>")
print("BLOTATO_TT_ACCOUNT_ID = <TikTok account id>")
print("BLOTATO_FB_ACCOUNT_ID = <Facebook account id>")
print("BLOTATO_FB_PAGE_ID    = <Facebook page subaccount id>")
