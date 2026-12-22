import { chaveUsuario, sugerirUsuario, usuarioValido } from './usuario';

describe('usuário curto', () => {
  test.each([
    ['Ana Souza', [], 'ana.emaus'],
    ['Ana Lima', ['ana.emaus'], 'ana2.emaus'],
    ['Ana', ['ana.emaus', 'ANA2.emaus'], 'ana3.emaus'],
    ['João Pedro', [], 'joao.emaus'],
    ['Ícaro', [], 'icaro.emaus'],
    ['  ', [], 'usuario.emaus'],
  ])('sugere a partir de %s', (nome, ocupados, esperado) => {
    expect(sugerirUsuario(nome, ocupados)).toBe(esperado);
    expect(usuarioValido(esperado)).toBe(true);
  });

  test.each(['ab', 'ana emaus', 'ana..emaus', '.ana', 'ana@emaus', 'a'.repeat(41)])('recusa %s', (v) => {
    expect(usuarioValido(v)).toBe(false);
  });

  test('ignora maiúsculas e acentos', () => {
    expect(chaveUsuario('  Ána.EMAUS ')).toBe('ana.emaus');
    expect(usuarioValido('ANA.emaus')).toBe(true);
  });
});
