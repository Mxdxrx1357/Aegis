# CorporateAction


## Properties

Name | Type | Description | Notes
------------ | ------------- | ------------- | -------------
**id** | **UUID** |  | [readonly] 
**instrument_id** | **UUID** |  | [readonly] 
**action_type** | [**ActionTypeEnum**](ActionTypeEnum.md) |  | [readonly] 
**status** | [**StatusEnum**](StatusEnum.md) |  | [readonly] 
**ex_date** | **date** | First trading day the action applies. | [readonly] 
**record_date** | **date** |  | [readonly] 
**pay_date** | **date** |  | [readonly] 
**amount** | **decimal.Decimal** | Cash amount per share for dividends. | [readonly] 
**ratio** | **decimal.Decimal** | Split ratio, for example 2 for a 2-for-1 split. | [readonly] 
**currency** | **str** |  | [readonly] 
**metadata** | **object** |  | [readonly] 
**created_at** | **datetime** |  | [readonly] 
**updated_at** | **datetime** |  | [readonly] 

## Example

```python
from aegis_generated.models.corporate_action import CorporateAction

# TODO update the JSON string below
json = "{}"
# create an instance of CorporateAction from a JSON string
corporate_action_instance = CorporateAction.from_json(json)
# print the JSON string representation of the object
print(CorporateAction.to_json())

# convert the object into a dict
corporate_action_dict = corporate_action_instance.to_dict()
# create an instance of CorporateAction from a dict
corporate_action_from_dict = CorporateAction.from_dict(corporate_action_dict)
```
[[Back to Model list]](../README.md#documentation-for-models) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to README]](../README.md)


