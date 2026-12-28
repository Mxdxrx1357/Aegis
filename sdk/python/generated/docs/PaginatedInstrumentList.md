# PaginatedInstrumentList


## Properties

Name | Type | Description | Notes
------------ | ------------- | ------------- | -------------
**count** | **int** |  | 
**next** | **str** |  | [optional] 
**previous** | **str** |  | [optional] 
**results** | [**List[Instrument]**](Instrument.md) |  | 

## Example

```python
from aegis_generated.models.paginated_instrument_list import PaginatedInstrumentList

# TODO update the JSON string below
json = "{}"
# create an instance of PaginatedInstrumentList from a JSON string
paginated_instrument_list_instance = PaginatedInstrumentList.from_json(json)
# print the JSON string representation of the object
print(PaginatedInstrumentList.to_json())

# convert the object into a dict
paginated_instrument_list_dict = paginated_instrument_list_instance.to_dict()
# create an instance of PaginatedInstrumentList from a dict
paginated_instrument_list_from_dict = PaginatedInstrumentList.from_dict(paginated_instrument_list_dict)
```
[[Back to Model list]](../README.md#documentation-for-models) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to README]](../README.md)


