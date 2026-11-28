// Réglages : où joindre chaque service
export const PORTS = { gateway: 28700, rides: 28711, pricing: 28712 } as const;

// Noms des messages : un objet par service appelé, une clé par message
export const RIDES = { request: 'rides.request', findOne: 'rides.find-one' } as const;
export const PRICING = { estimate: 'pricing.estimate' } as const;

// Forme des données échangées
export interface RideRequest {
  riderId: string;
  pickup: string;
  dropoff: string;
  distanceKm: number;
}

export interface Ride extends RideRequest {
  id: string;
  status: 'requested';
  priceCents: number;
  requestedAt: string;
}

export interface EstimateRequest {
  distanceKm: number;
}

export interface PriceEstimate {
  distanceKm: number;
  priceCents: number;
  currency: 'EUR';
}
