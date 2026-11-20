# Runbook 02: onboard a supplier and upload data as the customer would

**Goal:** a supplier with a rights grant, and their files uploaded through a link with nothing
installed. For the proof of concept you play the supplier.

## 1. Prepare the PoC files (once)

```bash
refinery poc download            # 5 public parquet files, checksums verified (about 370 MB)
refinery poc prepare             # writes the upload files to ./poc-data/upload/
```

`poc prepare` builds the 5,882-record support pool as two synthetic suppliers' upload files
(the two-supplier leak test needs both) plus a 2,000-document recall set.

## 2. Onboard the supplier (you, as operator)

```bash
refinery supplier add --name "PoC Supplier A"            # prints sup_...
refinery grant add --supplier sup_... --use training \
  --agreement ./poc-data/agreement.txt --tiers private,public
```

`--tiers private,public` lets Mechanical Turk see short cleaned excerpts for this supplier
(decision 32). Leave out `public` for a supplier that only allows your own people.

## 3. Create the upload link

```bash
refinery intake create --supplier sup_... --type support-tickets --expires-days 7
```

It prints a link like `https://<id>.lambda-url.us-west-2.on.aws/u/<token>`.

## 4. Upload as the customer

1. Open the link in any browser.
2. Drag in `poc-data/upload/supplier-a.jsonl` (and any other files for this supplier).
3. Press **Upload**. The page shows progress, resumes if the connection drops (reopen the
   link and choose the same file), and confirms when done.

Uploading the manifest starts the pipeline automatically. Follow it with
`refinery runs status <run> --watch` ([runbook 03](03-pii-cleaning.md)).

Operator shortcut without a browser: `refinery ingest FILE --supplier sup_... --type support-tickets`.
