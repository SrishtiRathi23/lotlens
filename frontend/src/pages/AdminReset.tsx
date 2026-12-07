import { useMutation, useQueryClient } from "@tanstack/react-query";
import { RotateCcw } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Page } from "../components/Layout";
import { api, ApiError } from "../lib/api";

/** /admin/reset: restore every demo edit (needs the ADMIN_TOKEN set on the server). */
export default function AdminReset() {
  const [token, setToken] = useState("");
  const qc = useQueryClient();
  const m = useMutation({ mutationFn: () => api.resetAll(token), onSuccess: () => qc.invalidateQueries() });
  function submit(e: FormEvent) { e.preventDefault(); if (token) m.mutate(); }
  return (
    <Page>
      <form onSubmit={submit} className="card p-6 max-w-md mx-auto mt-10 space-y-4">
        <h1 className="text-xl">Reset the demo</h1>
        <p className="text-sm text-ink-2">Restores every edited listing and clears fix decisions. The admin token is set on the server as ADMIN_TOKEN.</p>
        <div>
          <label htmlFor="token" className="text-sm font-semibold">Admin token</label>
          <input id="token" type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)}
            className="mt-1 w-full rounded-tile border border-line bg-white px-3 py-2 text-sm" />
        </div>
        <button className="btn btn-primary" disabled={!token || m.isPending}><RotateCcw size={15} aria-hidden />Reset all demo edits</button>
        {m.isSuccess && <p className="text-sm text-green-700" role="status">Done: {m.data.cars_reset} cars restored.</p>}
        {m.isError && <p className="text-sm text-red-600" role="alert">{m.error instanceof ApiError ? m.error.message : "Reset failed."}</p>}
      </form>
    </Page>
  );
}
