import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { summarize, type Health } from "./status";

function App() {
  const [text, setText] = useState("Checking services");
  useEffect(() => {
    fetch("/api/v1/health/ready")
      .then((r) => r.json())
      .then((h: Health) => setText(summarize(h)))
      .catch(() => setText("Cannot reach the server. Check that the backend is running."));
  }, []);
  return (
    <main style={{ maxWidth: 640, margin: "4rem auto", padding: "0 1rem", fontFamily: "system-ui" }}>
      <h1>Contest Platform</h1>
      <p>{text}</p>
    </main>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
