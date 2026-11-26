import { RpcException } from '@nestjs/microservices';
import { PricingService } from './pricing.service.js';

describe('PricingService', () => {
  const pricing = new PricingService();

  it('applique la prise en charge et le prix au kilomètre', () => {
    expect(pricing.estimate(10)).toEqual({ distanceKm: 10, priceCents: 1450, currency: 'EUR' });
  });

  it('applique le minimum sur une course courte', () => {
    expect(pricing.estimate(1).priceCents).toBe(700);
  });

  it('refuse une distance nulle ou négative', () => {
    expect(() => pricing.estimate(0)).toThrow(RpcException);
    expect(() => pricing.estimate(-3)).toThrow(RpcException);
  });
});
