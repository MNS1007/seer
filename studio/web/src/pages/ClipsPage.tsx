import { useMemo, useState } from "react";
import { api } from "../lib/api";
import { useAsync } from "../lib/hooks";
import { useRun } from "../lib/run";
import type { Clip } from "../lib/types";
import ClipCard from "../components/ClipCard";
import s from "./ToolPage.module.css";

export default function ClipsPage() {
  const { runs } = useRun();
  const { data, error } = useAsync(() => api<Clip[]>("/api/clips"), [runs.length]);
  const [filter, setFilter] = useState("");
  const [dry, setDry] = useState(true);
  const all = data || [];
  const byId = useMemo(() => new Map(all.map((c) => [c.id, c])), [all]);
  const shown = filter ? all.filter((c) => `${c.case_id}/${c.run_id}` === filter) : all;
  const keys = [...new Set(all.map((c) => `${c.case_id}/${c.run_id}`))];
  return (
    <div className={s.page}>
      <header className={s.head}>
        <div>
          <h1 className="h2">Clips</h1>
          <p className="soft">Every clip with its exact spec. Recreate sends it again unchanged, fork changes one thing, continue starts from its last frame.</p>
        </div>
        <div className={s.actions}>
          <label className="field inline"><span>Run</span>
            <select value={filter} onChange={(e) => setFilter(e.target.value)}>
              <option value="">All runs ({all.length} clips)</option>
              {keys.map((k) => <option key={k} value={k}>{k.replace(/_/g, " ")}</option>)}
            </select>
          </label>
          <label className="check"><input type="checkbox" checked={dry} onChange={(e) => setDry(e.target.checked)} /> Dry run: show the request, send nothing</label>
        </div>
      </header>
      {error && <div className="notice">Could not load clips: {error}</div>}
      <div className={s.cards}>
        {shown.map((c) => <ClipCard key={c.id} clip={c} parent={c.spec?.parent ? byId.get(c.spec.parent) : null} dry={dry} />)}
      </div>
      {data && !shown.length && <p className="soft">No clips yet. Run a case or generate one in the sim lab.</p>}
    </div>
  );
}
