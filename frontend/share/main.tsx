import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import "./share.css";
import { ShareApp } from "./ShareApp";

const root = document.getElementById("root");
if (root) {
  createRoot(root).render(
    <StrictMode>
      <ShareApp />
    </StrictMode>,
  );
}
