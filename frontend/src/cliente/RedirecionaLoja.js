// /cliente/... (links antigos, já enviados a clientes) -> endereço de hoje, sem perder o resto do endereço.
import React from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { caminhoNovo } from './rotas';

export default function RedirecionaLoja() {
  const { pathname, search, hash } = useLocation();
  return <Navigate to={caminhoNovo(pathname, search, hash)} replace />;
}
