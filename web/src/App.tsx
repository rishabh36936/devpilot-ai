import { useEffect, useState } from "react";
import { session } from "./api/client";
import { Shell } from "./components/Shell";
import { SignIn } from "./views/SignIn";
import { Overview } from "./views/Overview";
import { Chat } from "./views/Chat";
import { KnowledgeBase } from "./views/KnowledgeBase";
import { Tools } from "./views/Tools";
import { History } from "./views/History";
import { Settings } from "./views/Settings";

export type ViewId = "overview" | "chat" | "kb" | "tools" | "history" | "settings";
export const VIEWS: ViewId[] = ["overview", "chat", "kb", "tools", "history", "settings"];

// The view lives in the URL hash, so refresh and browser back/forward keep the user where they were.
function viewFromHash(): ViewId {
  const id = window.location.hash.replace(/^#\/?/, "") as ViewId;
  return VIEWS.includes(id) ? id : "chat";
}

export function App() {
  const [view, setView] = useState<ViewId>(viewFromHash);
  const [signedIn, setSignedIn] = useState<boolean>(() => session.get() !== null);

  useEffect(() => {
    const onHash = () => setView(viewFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  if (!signedIn) {
    return <SignIn onSignedIn={() => setSignedIn(true)} />;
  }

  const go = (next: ViewId) => {
    if (window.location.hash !== `#/${next}`) window.location.hash = `/${next}`;
    setView(next);
  };
  const signOut = () => {
    session.clear();
    setSignedIn(false);
  };

  return (
    <Shell view={view} onNavigate={go} onSignOut={signOut}>
      {view === "overview" && <Overview onNavigate={go} />}
      {view === "chat" && <Chat />}
      {view === "kb" && <KnowledgeBase />}
      {view === "tools" && <Tools />}
      {view === "history" && <History onNavigate={go} />}
      {view === "settings" && <Settings onSignOut={signOut} />}
    </Shell>
  );
}
