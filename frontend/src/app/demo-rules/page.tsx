import type { ReactNode } from "react";

import rules from "@/data/demo-rules.json";

export const metadata = { title: "Demo rules (DEMO)" };

export default function DemoRulesPage(): ReactNode {
  return (
    <div className="page">
      <h1>Demo rules</h1>
      <p>
        Every value below was chosen by this build so the demo can run. None is a bank policy, none is
        approved by a subject-matter expert, and none settles the open decision it stands in for. Version{" "}
        {rules.version}, label {rules.label}.
      </p>
      <div className="table-scroll" role="region" aria-label="Demo rules table" tabIndex={0}>
        <table className="cds--data-table cds--data-table--md" aria-label="Demo rules">
          <thead>
            <tr>
              <th scope="col">Rule</th>
              <th scope="col">Stands in for</th>
              <th scope="col">Statement</th>
            </tr>
          </thead>
          <tbody>
            {rules.rules.map((r) => (
              <tr key={r.id}>
                <th scope="row">{r.id}</th>
                <td>{r.stands_in_for}</td>
                <td>{r.statement}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
