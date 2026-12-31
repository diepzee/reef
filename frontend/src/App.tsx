import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { entryPath, readEntry } from "./activationEntry";

import { AppShell } from "./components/AppShell";
import { IndexProvider } from "./IndexProvider";
import AddFile from "./views/AddFile";
import ArtifactView from "./views/ArtifactView";
import Editor from "./views/Editor";
import ExportView from "./views/ExportView";
import GraphView from "./views/GraphView";
import Home from "./views/Home";
import { ConnectPage as Connect } from "./views/Connect";
import Invited from "./views/Invited";
import InvitedNote from "./views/InvitedNote";
import InviteToReef from "./views/InviteToReef";
import NewEngram from "./views/NewEngram";
import NewSpace from "./views/NewSpace";
import EngramView from "./views/EngramView";
import OldAddress from "./views/OldAddress";
import Profile from "./views/Profile";
import Settings from "./views/Settings";
import Memory from "./views/Memory";
import DreamJournal from "./views/DreamJournal";
import SharedArtifactView from "./views/SharedArtifactView";
import SignedOut from "./views/SignedOut";
import SpaceView from "./views/SpaceView";
import TripExample from "./views/TripExample";

/** Everything that requires a session: shell chrome plus the inner routes. */
function EntryHome() {
  const { search } = useLocation();
  const entry = readEntry(search);
  return entry ? <Navigate replace to={entry === "unknown" ? "/connect?entry=unknown" : entryPath(entry)} /> : <Home />;
}

function AuthedApp() {
  return (
    <IndexProvider>
      <AppShell>
        <Routes>
          <Route path="/" element={<EntryHome />} />
          <Route path="/graph" element={<GraphView />} />
          <Route path="/shared/:shareId" element={<SharedArtifactView />} />
          <Route path="/export" element={<ExportView />} />
          <Route path="/profile" element={<Profile />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="/memory" element={<Memory />} />
          <Route path="/dreams" element={<DreamJournal />} />
          <Route path="/spaces/new" element={<NewSpace />} />
          <Route path="/invite" element={<InviteToReef />} />
          <Route path="/invited/:spaceId/note/:noteId" element={<InvitedNote />} />
          <Route path="/invited/:spaceId" element={<Invited />} />
          <Route path="/connect" element={<Connect />} />
          <Route path="/add" element={<AddFile />} />
          <Route path="/example-trip" element={<TripExample />} />
          <Route path="/new" element={<NewEngram />} />
          <Route path="/s/:space" element={<SpaceView />} />
          <Route path="/s/:space/new" element={<NewEngram />} />
          <Route path="/s/:space/engram/*" element={<EngramView />} />
          <Route path="/s/:space/artifact/:artifact" element={<ArtifactView />} />
          <Route path="/s/:space/e/*" element={<Editor />} />
          <Route path="/index" element={<OldAddress kind="engram" />} />
          <Route path="/artifacts" element={<OldAddress kind="artifact" />} />
          <Route path="/files" element={<OldAddress kind="file" />} />
          <Route path="/tags" element={<OldAddress />} />
        </Routes>
      </AppShell>
    </IndexProvider>
  );
}

export default function App() {
  return (
    <BrowserRouter basename="/app">
      <Routes>
        <Route path="/signed-out" element={<SignedOut />} />
        <Route path="*" element={<AuthedApp />} />
      </Routes>
    </BrowserRouter>
  );
}
