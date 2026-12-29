// Rotas do domínio do cliente (emausburguer.com.br): a loja na raiz e as outras páginas públicas.
// Nenhuma tela do Gestor existe aqui; o que não for da loja, o ClienteApp manda para "/".
import React from 'react';
import { Routes, Route } from 'react-router-dom';
import ClienteApp from './ClienteApp';
import RedirecionaLoja from './RedirecionaLoja';
import ReservarPage from '../reservar/ReservarPage';
import PrivacidadePage from '../reservar/PrivacidadePage';
import CartaPublicaPage from '../pages/CartaPublicaPage';
import api from '../lib/api';

export default function RotasDoCliente() {
  return (
    <Routes>
      <Route path="/pedir/*" element={<RedirecionaLoja />} />
      <Route path="/cliente/*" element={<RedirecionaLoja />} />
      <Route path="/reservar" element={<ReservarPage />} />
      <Route path="/privacidade" element={<PrivacidadePage />} />
      <Route path="/carta/:codigo" element={<CartaPublicaPage api={api} />} />
      <Route path="/*" element={<ClienteApp />} />
    </Routes>
  );
}
