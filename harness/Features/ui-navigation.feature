Feature: basic user interface navigation

  Scenario: the new-colony flow opens its scenario page
    Given the main menu is open
    When I click button "New colony"
    Then window "Page_SelectScenario" is open
    When I press key "Escape"
    Then window "Page_SelectScenario" is closed

  Scenario: the research tab opens and closes in a loaded colony
    Given the save "test-colony" is loaded
    When I open the "Research" tab
    Then window "MainTabWindow_Research" is open
    When I press key "Escape"
    Then window "MainTabWindow_Research" is closed
    And no errors were logged
