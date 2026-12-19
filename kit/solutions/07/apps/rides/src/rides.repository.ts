import { Injectable, type OnModuleDestroy, type OnModuleInit } from '@nestjs/common';
import pg from 'pg';
import type { Ride } from '@hopla/contracts';

// Les courses de rides, dans sa base PostgreSQL : rides est le seul service à s'y connecter.
@Injectable()
export class RidesRepository implements OnModuleInit, OnModuleDestroy {
  private readonly pool = new pg.Pool({ connectionString: process.env.DATABASE_URL });

  async onModuleInit(): Promise<void> {
    await this.pool.query(`
      CREATE TABLE IF NOT EXISTS rides (
        id           text PRIMARY KEY,
        rider_id     text NOT NULL,
        pickup       text NOT NULL,
        dropoff      text NOT NULL,
        distance_km  double precision NOT NULL,
        status       text NOT NULL,
        price_cents  integer NOT NULL,
        requested_at timestamptz NOT NULL
      )`);
  }

  async onModuleDestroy(): Promise<void> {
    await this.pool.end();
  }

  async insert(ride: Ride): Promise<void> {
    await this.pool.query(
      'INSERT INTO rides (id, rider_id, pickup, dropoff, distance_km, status, price_cents, requested_at) VALUES ($1, $2, $3, $4, $5, $6, $7, $8)',
      [ride.id, ride.riderId, ride.pickup, ride.dropoff, ride.distanceKm, ride.status, ride.priceCents, ride.requestedAt],
    );
  }

  async findById(id: string): Promise<Ride | undefined> {
    const { rows } = await this.pool.query('SELECT * FROM rides WHERE id = $1', [id]);
    return rows[0] && toRide(rows[0]);
  }

  async markCompleted(id: string): Promise<Ride | undefined> {
    const { rows } = await this.pool.query("UPDATE rides SET status = 'completed' WHERE id = $1 RETURNING *", [id]);
    return rows[0] && toRide(rows[0]);
  }
}

// Une ligne de la table (noms en snake_case) vers l'objet Ride du contrat.
function toRide(row: Record<string, any>): Ride {
  return {
    id: row.id,
    riderId: row.rider_id,
    pickup: row.pickup,
    dropoff: row.dropoff,
    distanceKm: row.distance_km,
    status: row.status,
    priceCents: row.price_cents,
    requestedAt: row.requested_at.toISOString(),
  };
}
