# Project a single DisMech Disease JSON into Mech tree JSON (2026-12-12).
# Scope component IDs to the disease. Preserve ambiguous/unresolved names as
# outgoing references. Only the pathophysiology and phenotypes sections are in scope.
def component_id($disease; $section; $name):
  "\($disease)#\($section)/\($name | @uri)";
def named: select(type == "string") | select(test("\\S"));

. as $disease
| .disease_term.term.id as $id
| if ($id | type) != "string" or ($id | length) == 0
  then error("a disease_term.term.id is required") else . end
| [
    ($disease.pathophysiology[]? | {
      id: component_id($id; "pathophysiology"; .name), label: .name,
      group: "Disease components", categories: ["Pathophysiology"],
      section: "pathophysiology", predicate: "downstream", targets: [.downstream[]?.target | named]
    }),
    ($disease.phenotypes[]? | {
      id: component_id($id; "phenotypes"; .name), label: .name,
      group: "Disease components", categories: ["Phenotypes"],
      section: "phenotypes", predicate: "sequelae", targets: [.sequelae[]?.target | named]
    })
  ] as $components
| {
    title: ("DisMech · " + $disease.name),
    records: [
      {
        id: $id, label: $disease.name, group: "Disorders",
        categories: [($disease.category | named) // "Uncategorized"],
        relations: (
          [$disease.parents[]? | {predicate: "parents", target: ., label: .}]
          + [$components[] | {predicate: .section, target: .id, label: .label}]
        )
      },
      ($components[] | . as $component | {
        id, label, group, categories,
        relations: [
          $component.targets[] as $name
          | [$components[] | select(.label == $name)] as $matches
          | {predicate: $component.predicate, label: $name,
             target: (if ($matches | length) == 1 then $matches[0].id
                      else component_id($id; "unresolved"; $name) end)}
        ]
      })
    ]
  }
