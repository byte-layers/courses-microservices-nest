// Le contrat entre les services de Hopla : le nom de chaque message,
// la forme de ses données, et le port de chaque service.
// Gateway, rides et pricing l'importent tous : un nom change ici, il change partout.

export const PORTS = {
  gateway: 28700, // HTTP, la seule porte ouverte aux clients
  rides: 28711, // TCP, entre services
  pricing: 28712, // TCP, entre services
} as const;

export const RIDES = {
  request: 'rides.request',
  findOne: 'rides.find-one',
} as const;

export const PRICING = {
  estimate: 'pricing.estimate',
} as const;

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

// La forme d'une erreur renvoyée par un service : un statut HTTP et un message.
export interface ServiceError {
  status: number;
  message: string;
}
