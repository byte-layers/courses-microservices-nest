// Réglages : où joindre chaque service
export const PORTS = { gateway: 28700, rides: 28711, pricing: 28712 } as const;

// Noms des messages : un objet par service appelé, une clé par message
export const RIDES = { request: 'rides.request', findOne: 'rides.find-one', complete: 'rides.complete' } as const;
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
  status: 'requested' | 'completed';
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

export const RABBITMQ = {
  url: 'amqp://hopla:hopla@127.0.0.1:28720',
  rideEvents: 'hopla.ride-events',
  invoicingQueue: 'invoicing.ride-events',
  notificationsQueue: 'notifications.ride-events',
} as const;

export const EVENTS = { rideCompleted: 'ride.completed' } as const;

export interface RideCompleted {
  rideId: string;
  riderId: string;
  priceCents: number;
  completedAt: string;
}

export const KAFKA = {
  brokers: ['127.0.0.1:28730'],
  rideEvents: 'ride-events',
} as const;
