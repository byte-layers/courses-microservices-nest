import type { ClientProxy } from '@nestjs/microservices';
import { of } from 'rxjs';
import { PRICING } from '@hopla/contracts';
import { RidesService } from './rides.service.js';

describe('RidesService', () => {
  const request = { riderId: 'r-1', pickup: 'Capitole', dropoff: 'Gare Matabiau', distanceKm: 10 };

  it('demande le prix à pricing et le garde dans la course', async () => {
    const send = vi.fn().mockReturnValue(of({ distanceKm: 10, priceCents: 1450, currency: 'EUR' }));
    const rides = new RidesService({ send } as unknown as ClientProxy);

    const ride = await rides.request(request);

    expect(send).toHaveBeenCalledWith(PRICING.estimate, { distanceKm: 10 });
    expect(ride.priceCents).toBe(1450);
    expect(rides.findOne(ride.id)).toEqual(ride);
  });
});
