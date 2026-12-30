# Bundled RimSort Community Rules database

The bundled `communityRules.json` is a snapshot of [RimSort/Community-Rules-Database](https://github.com/RimSort/Community-Rules-Database).

- Upstream commit: `ab470f6cc318629519c873f8820adf28d4a24660`
- Upstream commit date: 2026-10-23
- Upstream database timestamp: `1789239946`
- Entries at snapshot time: 631 package IDs
- License: CC0-1.0 (see [LICENSE](LICENSE))

Update it deliberately with:

```bash
rimworld-mod-validator update-community-rules
```

A refreshed database changes the knowledge available to future reports. Record the report's `communityRulesTimestamp` when comparing analyses across time. The snapshot contains load-order hints and incompatibility declarations; it is not a runtime compatibility oracle.