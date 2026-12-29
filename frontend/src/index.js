import React from "react";
import ReactDOM from "react-dom/client";
import "@/index.css";
import App from "@/App";

const root = ReactDOM.createRoot(document.getElementById("root"));
// StrictMode removido para evitar double-mount que causa problemas com Socket.IO
// O script do <head> (plugins/html-da-loja) já mandou para outra página: não abre o app nesta.
if (!window.__trocandoDePagina) root.render(<App />);
