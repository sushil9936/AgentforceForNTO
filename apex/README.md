# Apex tool action

`GetOrderStatus` is the invocable Apex class the agent calls in Step 3 to look
up live order data. It's the "tool" in the tool-calling loop.

The source lives in `../force-app/main/default/classes/`:
`GetOrderStatus.cls` and `GetOrderStatusTest.cls` (happy path, null fields,
not-found, and bulk invocation).

## Design note (why it's faithful)
The method returns **structured facts, and null when a value is absent** — it never
default-fills a missing delivery date or tracking number. That's the discipline
that lets the agent stay honest: the LLM writes the prose, but it can only speak to
the fields Apex actually returned. If `Delivery_Date__c` is null in the record, the
agent has nothing to state, so it says the date isn't available yet rather than
inventing one.

`with sharing` makes the query run under the calling user's permissions
(the EinsteinServiceAgent User), so record access is governed by that user's
object + field-level security — see the permission steps in `../BUILD_GUIDE.md`.

## Custom object it depends on: `NTO_Order__c`
The object and fields are in `../force-app/main/default/objects/NTO_Order__c/`
(deployed by the BUILD_GUIDE fast path). For reference, the schema is:

| Field API name        | Type        | Notes                                  |
|-----------------------|-------------|----------------------------------------|
| `Name`                | Text (std)  | Used as the order number (e.g. "1001") |
| `Status__c`           | Text/Picklist | e.g. Shipped, Processing             |
| `Item__c`             | Text        | Product name                           |
| `Delivery_Date__c`    | Date        | **Leave null on one record** for the faithfulness test |
| `Tracking_Number__c`  | Text        | Also leave null on that same record    |

Seed a few records, including:
- a happy-path order (all fields populated),
- one with `Delivery_Date__c` and `Tracking_Number__c` **null** (the anti-
  hallucination test — the agent must not invent them),
- and simply omit an order number (e.g. "9999") to test the not-found path.

The records this project's eval expects (`scenarios.json` and `knowledge.md`
assume exactly these):

| Name | Status__c | Item__c | Delivery_Date__c | Tracking_Number__c |
|---|---|---|---|---|
| 1001 | Shipped | Trailblazer Rain Jacket | 2026-08-05 | 1Z999AA10123456784 |
| 1002 | Processing | Alpine Hiking Boots | *(null)* | *(null)* |

```bash
sf data create record --target-org dev-org --sobject NTO_Order__c \
  --values "Name=1001 Status__c=Shipped Item__c='Trailblazer Rain Jacket' Delivery_Date__c=2026-08-05 Tracking_Number__c=1Z999AA10123456784"
sf data create record --target-org dev-org --sobject NTO_Order__c \
  --values "Name=1002 Status__c=Processing Item__c='Alpine Hiking Boots'"
```

## Deploy
Deploy with the Salesforce CLI (see the fast path in `../BUILD_GUIDE.md`). Then
grant the EinsteinServiceAgent User **Apex Class Access** to `GetOrderStatus` plus
**object + field-level Read** on `NTO_Order__c` (both layers are required). The
`NTO_Agent_Access` permission set in `force-app/` grants exactly that.
