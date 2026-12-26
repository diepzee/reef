import { BrowserRouter, Route, Routes } from "react-router-dom";

import { AppShell } from "./components/AppShell";
import { IndexProvider } from "./IndexProvider";
import Artifacts from "./views/Artifacts";
import ArtifactView from "./views/ArtifactView";
import Editor from "./views/Editor";
import ExportView from "./views/ExportView";
import Files from "./views/Files";
import Home from "./views/Home";
import IndexView from "./views/IndexView";
import { ConnectPage as Connect } from "./views/Connect";
import Invited from "./views/Invited";
import InviteToReef from "./views/InviteToReef";
import NewEngram from "./views/NewEngram";
import NewSpace from "./views/NewSpace";
import EngramView from "./views/EngramView";
import Profile from "./views/Profile";
import Memory from "./views/Memory";
import DreamJournal from "./views/DreamJournal";
import SharedArtifactView from "./views/SharedArtifactView";
import SignedOut from "./views/SignedOut";
import SpaceView from "./views/SpaceView";
import Tagged from "./views/Tagged";

/** Everything that requires a session: shell chrome plus the inner routes. */
function AuthedApp() {
  return (
    <IndexProvider>
      <AppShell>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/index" element={<IndexView />} />
          <Route path="/artifacts" element={<Artifacts />} />
          <Route path="/shared/:shareId" element={<SharedArtifactView />} />
          <Route path="/files" element={<Files />} />
          <Route path="/tags" element={<Tagged />} />
          <Route path="/export" element={<ExportView />} />
          <Route path="/profile" element={<Profile />} />
          <Route path="/memory" element={<Memory />} />
          <Route path="/dreams" element={<DreamJournal />} />
          <Route path="/spaces/new" element={<NewSpace />} />
          <Route path="/invite" element={<InviteToReef />} />
          <Route path="/invited/:spaceId" element={<Invited />} />
          <Route path="/connect" element={<Connect />} />
          <Route path="/s/:space" element={<SpaceView />} />
          <Route path="/s/:space/new" element={<NewEngram />} />
          <Route path="/s/:space/engram/*" element={<EngramView />} />
          <Route path="/s/:space/artifact/:artifact" element={<ArtifactView />} />
          <Route path="/s/:space/e/*" element={<Editor />} />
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
