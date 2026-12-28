# Plastic parts

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/solidcraft/docs/book/src/guide/plastic.md. Do not edit here. -->
!!! info "This page belongs to SolidCraft CAD"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/book/src/guide/plastic.md`](https://github.com/xsession/solidcraft/blob/34b20ca5dfeca55ccf22b88260a2766b2b4f71f3/docs/book/src/guide/plastic.md). To change it, change it there.


MODEL → CREATE lists the plastic enclosure features:

- **Boss** (`plastic.boss`): screw bosses with a hole, fillets and optional ribs.
- **Lip / Groove** (`plastic.lip`): the mating lip and groove along a shell's opening.
- **Snap Fit** (`plastic.snap_fit`): a cantilever snap hook and its catch.
- **Rest** (`plastic.rest`): a pad for a part to rest on.
- **Plastic Rules** (`plastic.manage_rules`, `plastic.assign_rule`): wall thickness, draft and
  clearance per material, used as the features' defaults.

Plastic Rules are in MANAGE → RULES. Rib and web in MODEL → CREATE complete the set. These features are checked against
hand-computed geometry.
