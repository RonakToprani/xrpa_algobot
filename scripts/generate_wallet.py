"""
One-time wallet generation script.
Run OFFLINE. Write down the seed phrase before running on any networked machine.

Usage: python scripts/generate_wallet.py
"""

import sys
import os
import getpass

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wallet.xrpl_wallet import XRPLWallet


def main():
    print("=" * 60)
    print("XRPL HOT WALLET GENERATOR")
    print("=" * 60)
    print("WARNING: This generates a new XRPL keypair for the bot.")
    print("DO NOT share the seed phrase. DO NOT commit it to git.")
    print("Fund this wallet with a maximum of 500 XRP.")
    print()

    keystore_path = input("Keystore path [.keystore/wallet.enc]: ").strip() or ".keystore/wallet.enc"
    passphrase = getpass.getpass("Set keystore passphrase: ")
    confirm = getpass.getpass("Confirm passphrase: ")

    if passphrase != confirm:
        print("Passphrases do not match. Aborting.")
        sys.exit(1)

    wallet = XRPLWallet.generate_new(keystore_path, passphrase)
    print()
    print(f"Wallet address: {wallet.classic_address}")
    print(f"Keystore saved to: {keystore_path}")
    print()
    print("NEXT STEPS:")
    print("1. Fund this address with your desired XRP amount (max 500 XRP recommended)")
    print("2. Set XRPL_KEYSTORE_PATH and XRPL_KEYSTORE_PASSPHRASE in your .env")
    print("3. For human oversight, add this address to MetaMask via XRPL Snap")
    print("   (https://snaps.metamask.io/snap/npm/xrpl-snap/)")


if __name__ == "__main__":
    main()
