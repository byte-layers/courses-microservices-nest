import { setTimeout as sleep } from 'node:timers/promises';
import { Injectable, Logger, type OnModuleDestroy, type OnModuleInit } from '@nestjs/common';
import pg from 'pg';

@Injectable()
export class InvoicingService implements OnModuleInit, OnModuleDestroy {
  private readonly logger = new Logger('invoicing');
  private readonly pool = new pg.Pool({ connectionString: process.env.DATABASE_URL });

  async onModuleInit(): Promise<void> {
    await this.pool.query(`
      CREATE TABLE IF NOT EXISTS invoices (
        ride_id     uuid PRIMARY KEY,
        price_cents integer NOT NULL,
        created_at  timestamptz NOT NULL DEFAULT now()
      )`);
  }

  async onModuleDestroy(): Promise<void> {
    await this.pool.end();
  }

  async generate(rideId: string, priceCents: number): Promise<void> {
    // La clé primaire ride_id rend la facturation idempotente : un même événement reçu deux fois ne crée qu'une facture.
    const { rowCount } = await this.pool.query(
      'INSERT INTO invoices (ride_id, price_cents) VALUES ($1, $2) ON CONFLICT (ride_id) DO NOTHING',
      [rideId, priceCents],
    );
    if (rowCount === 0) {
      this.logger.log(`facture de la course ${rideId} : déjà faite, ignorée`);
      return;
    }
    this.logger.log(`facture de la course ${rideId} : début`);
    await sleep(2000); // la génération du PDF prend du temps
    this.logger.log(`facture de la course ${rideId} : prête, ${priceCents / 100} €`);
  }
}
