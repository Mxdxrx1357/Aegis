# PaginatedCorporateActionList


## Properties

Name | Type | Description | Notes
------------ | ------------- | ------------- | -------------
**count** | **int** |  | 
**next** | **str** |  | [optional] 
**previous** | **str** |  | [optional] 
**results** | [**List[CorporateAction]**](CorporateAction.md) |  | 

## Example

```python
from aegis_generated.models.paginated_corporate_action_list import PaginatedCorporateActionList

# TODO update the JSON string below
json = "{}"
# create an instance of PaginatedCorporateActionList from a JSON string
paginated_corporate_action_list_instance = PaginatedCorporateActionList.from_json(json)
# print the JSON string representation of the object
print(PaginatedCorporateActionList.to_json())

# convert the object into a dict
paginated_corporate_action_list_dict = paginated_corporate_action_list_instance.to_dict()
# create an instance of PaginatedCorporateActionList from a dict
paginated_corporate_action_list_from_dict = PaginatedCorporateActionList.from_dict(paginated_corporate_action_list_dict)
```
[[Back to Model list]](../README.md#documentation-for-models) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to README]](../README.md)


