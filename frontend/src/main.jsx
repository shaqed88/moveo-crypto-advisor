import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import { LangRoot } from "./i18n.jsx";
import "./index.css";

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <LangRoot App={App} />
  </StrictMode>
);
