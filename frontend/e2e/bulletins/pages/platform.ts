import {createHmac} from 'node:crypto';
import {expect, type Page} from '@playwright/test';

/** The code an authentication application shows now (RFC 6238, SHA-1, 6 digits, 30 seconds). */
function codeOf(secret: string, at = Date.now()) {
  let bits = ''; for (const c of secret.replace(/[\s=]/g, '').toUpperCase()) bits += 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'.indexOf(c).toString(2).padStart(5, '0');
  const key = Buffer.from((bits.match(/.{8}/g) || []).map(b => parseInt(b, 2)));
  const step = Buffer.alloc(8); step.writeBigUInt64BE(BigInt(Math.floor(at / 30_000)));
  const h = createHmac('sha1', key).update(step).digest(); const o = h[19] & 15;
  return String((h.readUInt32BE(o) & 0x7fffffff) % 1_000_000).padStart(6, '0');
}

/** The console of the platform on a phone: a first sign-in with its second step, then the confirmations the server asks for. */
export class PlatformPage {
  private secret = ''; private used = '';
  constructor(private page: Page) {}
  /** A code serves once: the next one is waited for, as a person does in front of the application. */
  private async code() {
    while (codeOf(this.secret) === this.used) await this.page.waitForTimeout(1000);
    return this.used = codeOf(this.secret);
  }
  async signIn(account: {email: string; password: string}) {
    const p = this.page;
    await p.goto('/');
    await p.getByPlaceholder('nom@ecole.cd').fill(account.email); await p.locator('input[type=password]').fill(account.password);
    await p.getByRole('button', {name: 'Se connecter'}).click();
    await p.getByRole('button', {name: /Saisir la clé manuellement/}).click();
    this.secret = await p.getByLabel('Clé de configuration').innerText();
    await p.getByRole('button', {name: /Continuer|J’ai ajouté|Suivant/}).click();
    await p.getByLabel('Code à 6 chiffres').fill(await this.code());
    await p.getByRole('checkbox').check();
    await p.getByRole('button', {name: /Terminer|Continuer|Ouvrir|Accéder/}).click();
    await expect(p.getByRole('navigation', {name: 'Navigation rapide'})).toBeVisible({timeout: 60_000});
  }
  /** Presses, then gives the code if the server asks for a fresh one. `done` is what the person sees at the end. */
  async confirmed(press: () => Promise<unknown>, done: ReturnType<Page['locator']>) {
    await press();
    const ask = this.page.getByRole('dialog', {name: 'Confirmez avec votre code'});
    await expect(ask.or(done).first()).toBeVisible();
    if (await ask.isVisible()) await ask.locator('input').fill(await this.code());
    await expect(done.first()).toBeVisible();
  }
}
