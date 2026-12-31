# SkydoPyInvoice

Creates monthly hourly invoices in [Skydo](https://www.skydo.com) from the command line. It can stop at a draft, or number, finalise and email the invoice.

This is an unofficial tool. It uses the same private API as Skydo's website, so a change on their side can break it.

## What it does

- Bills every weekday of the month at 8 hours, with one line per week. It does not know about holidays or leave.
- Supports a rate override and a rate change partway through the month.
- Checks that your LUT covers the invoice's financial year before creating anything.
- Logs in with an email OTP and reuses the session until it expires.
- With `--finalize` or `--send`, builds the invoice PDF, shows a summary and asks before finalising.

## Install

Needs Python 3.9 or later.

```bash
git clone https://github.com/dtechterminal/SkydoPyInvoice.git
cd SkydoPyInvoice
python -m pip install -r requirements.frozen.txt
```

## Settings

Personal settings go in `~/.config/skydo-invoicer/config.json`, not in the code:

```json
{
  "lut_financial_years": {"AD0000000000000": "2026-27"},
  "invoice_number_format": "INV-{year}-M{month}"
}
```

- `lut_financial_years`: the year each LUT is approved for, as stated on its GST RFD-11A order. Add an entry when you get a new one.
- `invoice_number_format`: used by `--finalize` and `--send`. Numbers can be up to 16 characters.

## Usage

The client and item must already exist in Skydo, spelled the same way.

Prepare a draft:

```bash
python invoicer.py --email you@example.com --client-name "Client" --item-name "Consulting" \
  --lut AD0000000000000 --year 2026 --month 12
```

Add `--send` to finalise it and email it to the client, or `--finalize` to finalise without emailing.

| Option | Meaning |
|---|---|
| `--rate` | Hourly rate, instead of the item's saved rate |
| `--rate-change-date`, `--new-rate` | Use a new rate from this date (`YYYY-MM-DD`) |
| `--invoice-number` | Override the generated number |
| `--invoice-date` | Default: last day of the billed month, or today if that is still ahead |
| `--payment-terms` | `Immediate`, `Net 15`, `Net 30` (default), `Net 45` or `Net 60` |
| `--to`, `--cc`, `--bcc` | Replace the recipients Skydo has saved for the client |
| `--yes` | Skip the confirmation prompt |

Run `python invoicer.py --help` for the rest.

## Limits of `--finalize` and `--send`

- The client needs at least one earlier finalised invoice, because bank details are copied from it and checked against the draft.
- They handle export invoices paid into a Skydo local account. Invoices in INR, or with tax, discounts, SAC codes or payment links, have to be finalised in Skydo.

## Files kept on your computer

`~/.cache/skydo-invoicer/` holds the login session, downloaded fonts and logos, and a copy of each invoice PDF. Do not share or commit it.
