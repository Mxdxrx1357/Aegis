# Instrument


## Properties

Name | Type | Description | Notes
------------ | ------------- | ------------- | -------------
**id** | **UUID** |  | [readonly] 
**symbol** | **str** | Exchange ticker, for example BTCUSDT or AAPL. | [readonly] 
**name** | **str** |  | [readonly] 
**market** | [**MarketEnum**](MarketEnum.md) |  | [readonly] 
**exchange** | **str** | Venue or data source, for example BINANCE or NASDAQ. | [readonly] 
**base_currency** | **str** | Base asset. Blank for indices. | [readonly] 
**quote_currency** | **str** | Currency the price is quoted in. | [readonly] 
**tick_size** | **decimal.Decimal** | Smallest allowed price increment. | [readonly] 
**lot_size** | **decimal.Decimal** | Smallest allowed order quantity increment. | [readonly] 
**contract_size** | **decimal.Decimal** | Units of the base asset in one tradable unit. | [readonly] 
**timezone** | **str** | IANA time zone of the exchange session, for example Europe/London. | [readonly] 
**is_active** | **bool** | False when the instrument is delisted or no longer tracked. | [readonly] 
**available_timeframes** | **List[str]** | Timeframes a market data provider can actually serve for this instrument.  Equities, for example, are daily-only through the Yahoo and Stooq adapters, while crypto pairs support every intraday timeframe. The chart uses this list so it never asks for candles nobody can supply. | [readonly] 
**metadata** | **object** | Venue-specific attributes that do not deserve a column yet. | [readonly] 
**created_at** | **datetime** |  | [readonly] 
**updated_at** | **datetime** |  | [readonly] 

## Example

```python
from aegis_generated.models.instrument import Instrument

# TODO update the JSON string below
json = "{}"
# create an instance of Instrument from a JSON string
instrument_instance = Instrument.from_json(json)
# print the JSON string representation of the object
print(Instrument.to_json())

# convert the object into a dict
instrument_dict = instrument_instance.to_dict()
# create an instance of Instrument from a dict
instrument_from_dict = Instrument.from_dict(instrument_dict)
```
[[Back to Model list]](../README.md#documentation-for-models) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to README]](../README.md)


