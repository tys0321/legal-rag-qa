import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./styles/app.css";
import "./styles/ink.css";
import "./styles/casePolish.css";
import "./styles/legal.css";
import "./styles/caseLegal.css";
import "./styles/legalTools.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
