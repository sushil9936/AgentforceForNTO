@IsTest
private class GetOrderStatusTest {
    @TestSetup
    static void setup() {
        List<NTO_Order__c> orders = new List<NTO_Order__c>();
        orders.add(
            new NTO_Order__c(
                Name = '1001',
                Status__c = 'Shipped',
                Item__c = 'Trailblazer Rain Jacket',
                Delivery_Date__c = Date.newInstance(2026, 8, 5),
                Tracking_Number__c = '1Z999AA10123456784'
            )
        );
        orders.add(
            new NTO_Order__c(
                Name = '1002',
                Status__c = 'Processing',
                Item__c = 'Alpine Hiking Boots',
                Delivery_Date__c = null,
                Tracking_Number__c = null
            )
        );
        insert orders;
    }

    @IsTest
    static void testHappyPath() {
        GetOrderStatus.Request req = new GetOrderStatus.Request();
        req.orderNumber = '1001';

        List<GetOrderStatus.Response> results = GetOrderStatus.getOrderStatus(new List<GetOrderStatus.Request>{ req });

        System.assertEquals(1, results.size(), 'Should return exactly one response');
        GetOrderStatus.Response res = results[0];
        System.assertEquals(true, res.found, 'Order 1001 should be found');
        System.assertEquals('1001', res.orderNumber, 'Order number should echo back');
        System.assertEquals('Shipped', res.status, 'Status should be Shipped');
        System.assertEquals('Trailblazer Rain Jacket', res.item, 'Item should match');
        System.assertNotEquals(null, res.deliveryDate, 'Delivery date should be populated');
        System.assertNotEquals(null, res.trackingNumber, 'Tracking number should be populated');
    }

    @IsTest
    static void testNullFieldsNotInvented() {
        GetOrderStatus.Request req = new GetOrderStatus.Request();
        req.orderNumber = '1002';

        List<GetOrderStatus.Response> results = GetOrderStatus.getOrderStatus(new List<GetOrderStatus.Request>{ req });

        GetOrderStatus.Response res = results[0];
        System.assertEquals(true, res.found, 'Order 1002 should be found');
        System.assertEquals('Processing', res.status, 'Status should be Processing');
        System.assertEquals(null, res.deliveryDate, 'Null delivery date must not be default-filled');
        System.assertEquals(null, res.trackingNumber, 'Null tracking must not be default-filled');
    }

    @IsTest
    static void testOrderNotFound() {
        GetOrderStatus.Request req = new GetOrderStatus.Request();
        req.orderNumber = '9999';

        List<GetOrderStatus.Response> results = GetOrderStatus.getOrderStatus(new List<GetOrderStatus.Request>{ req });

        GetOrderStatus.Response res = results[0];
        System.assertEquals(false, res.found, 'Non-existent order should not be found');
        System.assertEquals('9999', res.orderNumber, 'Order number should echo back');
        System.assertEquals(null, res.status, 'Status should be null when not found');
        System.assertEquals(null, res.item, 'Item should be null when not found');
    }

    @IsTest
    static void testBulkInvocation() {
        List<GetOrderStatus.Request> requests = new List<GetOrderStatus.Request>();
        GetOrderStatus.Request r1 = new GetOrderStatus.Request();
        r1.orderNumber = '1001';
        requests.add(r1);

        GetOrderStatus.Request r2 = new GetOrderStatus.Request();
        r2.orderNumber = '1002';
        requests.add(r2);

        GetOrderStatus.Request r3 = new GetOrderStatus.Request();
        r3.orderNumber = '9999';
        requests.add(r3);

        List<GetOrderStatus.Response> results = GetOrderStatus.getOrderStatus(requests);

        System.assertEquals(3, results.size(), 'Should return one response per request');
        System.assertEquals(true, results[0].found, 'Order 1001 should be found');
        System.assertEquals(true, results[1].found, 'Order 1002 should be found');
        System.assertEquals(false, results[2].found, 'Order 9999 should not be found');
    }
}
