import { useCallback, useEffect, useState } from "react";
import { Trash2 } from "lucide-react";
import { api } from "../api";
import { Button, Card, CardBody, CardHeader } from "./ui";

interface LogLine {
  ts: string;
  level: string;
  message: string;
}

export function LogPanel() {
  const [lines, setLines] = useState<LogLine[]>([]);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      const data = await api.logs(120);
      setLines(data.logs);
    } catch {
      /* ignore */
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    const id = setInterval(load, 3000);
    return () => clearInterval(id);
  }, [load]);

  const clear = async () => {
    await api.clearLogs();
    setLines([]);
  };

  const levelColor = (level: string) => {
    switch (level) {
      case "ERROR":
        return "text-red-400";
      case "WARNING":
        return "text-amber-400";
      case "INFO":
        return "text-emerald-400";
      default:
        return "text-gray-400";
    }
  };

  return (
    <Card className="mt-6">
      <CardHeader
        title="Pipeline logs"
        subtitle="Live output from discover, score, tailor, and email stages"
        action={
          <Button variant="secondary" className="text-xs py-2" onClick={clear}>
            <Trash2 className="h-3.5 w-3.5" />
            Clear
          </Button>
        }
      />
      <CardBody className="p-0">
        <div className="max-h-64 overflow-y-auto rounded-b-4xl bg-[#1a1a1a] p-4 font-mono text-xs sm:max-h-80">
          {loading && <p className="text-gray-500">Loading logs…</p>}
          {!loading && lines.length === 0 && (
            <p className="text-gray-500">No logs yet — run the pipeline to see activity here.</p>
          )}
          {lines.map((ln, i) => (
            <div key={i} className="mb-1 break-words leading-relaxed">
              <span className={levelColor(ln.level)}>[{ln.level}]</span>{" "}
              <span className="text-gray-300">{ln.message}</span>
            </div>
          ))}
        </div>
      </CardBody>
    </Card>
  );
}
